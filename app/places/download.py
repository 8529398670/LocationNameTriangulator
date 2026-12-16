"""Fetches one area's places from Overture Maps into overture.db. Run as a
separate process (python -m app.places.download) by app/places/downloads.py,
so the memory pyarrow needs goes back when it ends.

Overture publishes 90 million places as a few large Parquet files, ordered by
location. Their footers say which row groups overlap a box, so only those, and
only the columns needed, are read, with HTTP range requests.

Reads one JSON line on stdin: { app_dir , bbox , max_mb , area_id }. With no
area_id it only works out the size. Writes JSON lines on stdout: progress, then
{ "done": ... } or { "error": ... }."""
from __future__ import annotations

import io
import json
import struct
import sys
import urllib.error
import urllib.request
from contextlib import closing
from datetime import datetime , timezone
from pathlib import Path
from typing import Any

from app.places.base import USER_AGENT
from app.places.overture import connect , delete_batch , plain

CATALOG = "https://stac.overturemaps.org/catalog.json"
RELEASE = "https://stac.overturemaps.org/{release}/places/place/"
# Every file is fetched from here, whatever the index says.
FILES_HOST = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
COLUMNS = [ "id" , "geometry" , "confidence" , "brand.names.primary" , "addresses" , "names.primary" , "operating_status" , "basic_category" , "taxonomy" ]
# Below this Overture itself doubts the place exists.
MIN_CONFIDENCE = 0.4
MB = 1024 * 1024


class DownloadError( Exception ):
    pass


def _get( url: str , headers: dict[ str , str ] | None = None ) -> bytes:
    request = urllib.request.Request( url , headers={ "User-Agent": USER_AGENT , **( headers or {} ) } )
    for attempt in range( 3 ):
        try:
            with urllib.request.urlopen( request , timeout=60 ) as response:  # noqa: S310 -- fixed https hosts
                return response.read()
        except ( OSError , urllib.error.URLError ) as error:
            refused = isinstance( error , urllib.error.HTTPError ) and error.code < 500
            if attempt == 2 or refused:
                raise DownloadError( f"Overture Maps could not be read ({error})" ) from None
    raise AssertionError( "unreachable" )


class RemoteFile( io.RawIOBase ):
    """A file behind HTTP range requests, for pyarrow to read pieces of."""

    def __init__( self , url: str , size: int ) -> None:
        self.url , self.size , self.at = url , size , 0

    def readable( self ) -> bool:
        return True

    def seekable( self ) -> bool:
        return True

    def tell( self ) -> int:
        return self.at

    def seek( self , offset: int , whence: int = 0 ) -> int:
        self.at = offset + ( 0 if whence == 0 else self.at if whence == 1 else self.size )
        return self.at

    def read( self , count: int = -1 ) -> bytes:
        end = self.size if count is None or count < 0 else min( self.size , self.at + count )
        if end <= self.at:
            return b""
        data = _get( self.url , { "Range": f"bytes={self.at}-{end - 1}" } )
        if len( data ) != end - self.at:
            raise DownloadError( "Overture Maps sent an incomplete answer" )
        self.at = end
        return data


def say( **values: Any ) -> None:
    print( json.dumps( values ) , flush=True )


def _pieces( release: str , bbox: list[ float ] ) -> list[ tuple[ Any , int , int ] ]:
    """( open file , row group , bytes to fetch ) for every piece that may
    hold places in bbox."""
    import pyarrow.parquet as parquet

    south , west , north , east = bbox
    base = RELEASE.format( release=release )
    items = [ link[ "href" ] for link in json.loads( _get( base + "collection.json" ) )[ "links" ] if link.get( "rel" ) == "item" ]
    pieces = []
    for number in range( len( items ) ):
        item = json.loads( _get( f"{base}{number:05d}/{number:05d}.json" ) )
        if not _overlap( item[ "bbox" ] , west , south , east , north ):
            continue
        asset = item[ "assets" ][ "aws" ]
        if not asset[ "href" ].startswith( FILES_HOST ):
            raise DownloadError( "Overture Maps has moved its files" )
        file = parquet.ParquetFile( RemoteFile( asset[ "href" ] , int( asset[ "file:size" ] ) ) , pre_buffer=True )
        first = file.metadata.row_group( 0 )
        index = { first.column( at ).path_in_schema: at for at in range( file.metadata.num_columns ) }
        wanted = [ at for path , at in index.items() if any( path == name or path.startswith( name + "." ) for name in COLUMNS ) ]
        for group in range( file.metadata.num_row_groups ):
            about = file.metadata.row_group( group )
            low = [ about.column( index[ name ] ).statistics.min for name in ( "bbox.xmin" , "bbox.ymin" ) ]
            high = [ about.column( index[ name ] ).statistics.max for name in ( "bbox.xmax" , "bbox.ymax" ) ]
            if _overlap( low + high , west , south , east , north ):
                pieces.append( ( file , group , sum( about.column( at ).total_compressed_size for at in wanted ) ) )
    return pieces


def _overlap( box: list[ float ] , west: float , south: float , east: float , north: float ) -> bool:
    return box[ 0 ] <= east and box[ 2 ] >= west and box[ 1 ] <= north and box[ 3 ] >= south


def _rows( table: Any , bbox: list[ float ] ) -> list[ tuple ]:
    """( overture id , name , address , lat , lon , brand , kind ) for the
    places worth keeping."""
    south , west , north , east = bbox
    out = []
    for row in table.to_pylist():
        shape = row[ "geometry" ]
        # A point in WKB: byte order, type 1, then x and y.
        if not shape or len( shape ) < 21:
            continue
        lon , lat = struct.unpack_from( "<dd" if shape[ 0 ] == 1 else ">dd" , shape , 5 )
        name = ( row.get( "names" ) or {} ).get( "primary" ) or ""
        if not ( south <= lat <= north and west <= lon <= east ) or not name:
            continue
        if ( row.get( "confidence" ) or 0 ) < MIN_CONFIDENCE or "closed" in ( row.get( "operating_status" ) or "" ):
            continue
        where = ( row.get( "addresses" ) or [ {} ] )[ 0 ] or {}
        region = ( where.get( "region" ) or "" ).split( "-" )[ -1 ]
        address = ", ".join( part for part in ( where.get( "freeform" ) , where.get( "locality" ) , f"{region} {where.get( 'postcode' ) or ''}".strip() ) if part )
        kinds = row.get( "taxonomy" ) or {}
        kind = " ".join( [ row.get( "basic_category" ) or "" , kinds.get( "primary" ) or "" , *( kinds.get( "alternates" ) or [] ) ] )
        brand = ( ( row.get( "brand" ) or {} ).get( "names" ) or {} ).get( "primary" ) or ""
        out.append( ( row[ "id" ] , name , address , lat , lon , brand , kind ) )
    return out


def run( job: dict[ str , Any ] ) -> None:
    bbox = job[ "bbox" ]
    release = str( json.loads( _get( CATALOG ) )[ "latest" ] )
    if not all( part.isalnum() for part in release.replace( "." , "-" ).split( "-" ) ):
        raise DownloadError( "Overture Maps' index could not be read" )
    pieces = _pieces( release , bbox )
    total = sum( size for _ , _ , size in pieces )
    megabytes = round( total / MB , 1 )
    if total > job[ "max_mb" ] * MB:
        raise DownloadError( f"that area needs about {megabytes:.0f} MB, more than places.download_max_mb allows ({job[ 'max_mb' ]} MB); pick a smaller one" )
    if not job.get( "area_id" ):
        say( done=True , megabytes=megabytes , release=release )
        return
    with closing( connect( Path( job[ "app_dir" ] ) ) ) as connection:
        # What a download cut short left behind.
        stray = connection.execute( "SELECT DISTINCT batch FROM places WHERE batch NOT IN ( SELECT batch FROM areas )" ).fetchall()
        for ( batch , ) in stray:
            delete_batch( connection , batch )
        connection.commit()
        batch = max( connection.execute( "SELECT COALESCE( MAX( batch ) , 0 ) FROM places" ).fetchone()[ 0 ] ,
                     connection.execute( "SELECT COALESCE( MAX( batch ) , 0 ) FROM areas" ).fetchone()[ 0 ] ) + 1
        count = fetched = 0
        for file , group , size in pieces:
            for row in _rows( file.read_row_group( group , columns=COLUMNS ) , bbox ):
                added = connection.execute( "INSERT INTO places ( batch, overture_id, name, address, lat, lon ) VALUES ( ?, ?, ?, ?, ?, ? )" , ( batch , *row[ :5 ] ) )
                connection.execute( "INSERT INTO places_text ( rowid, name, brand, kind ) VALUES ( ?, ?, ?, ? )" ,
                                    ( added.lastrowid , plain( row[ 1 ] ) , plain( row[ 5 ] ) , plain( row[ 6 ] ) ) )
                count += 1
            connection.commit()
            fetched += size
            say( percent=int( 100 * fetched / max( 1 , total ) ) )
        old = connection.execute( "SELECT batch FROM areas WHERE id = ?" , ( job[ "area_id" ] , ) ).fetchone()
        if old is None:
            raise DownloadError( "the area was removed meanwhile" )
        connection.execute( "UPDATE areas SET batch = ?, release = ?, places = ?, finished_at = ? WHERE id = ?" ,
                            ( batch , release , count , datetime.now( timezone.utc ).isoformat( timespec="seconds" ) , job[ "area_id" ] ) )
        if old[ 0 ]:
            delete_batch( connection , old[ 0 ] )
        connection.commit()
    say( done=True , megabytes=megabytes , release=release , places=count )


if __name__ == "__main__":
    try:
        run( json.loads( sys.stdin.readline() ) )
    except DownloadError as problem:
        say( error=str( problem ) )
    except Exception as problem:  # noqa: BLE001 -- the owner's screen shows it
        say( error=f"the download failed ({type( problem ).__name__}: {str( problem )[ :200 ]})" )
