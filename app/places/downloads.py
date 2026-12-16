"""The downloaded areas: the list, and one download at a time, each in a
process of its own (app/places/download.py)."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any , Callable

from app.places.base import Area , ProviderError
from app.places.overture import connect , delete_batch

ESTIMATE_TIMEOUT = 120
# The folder holding app/, whatever directory the server was started from.
ROOT = Path( __file__ ).resolve().parent.parent.parent


class BusyError( Exception ):
    """A download is already running."""


@dataclass
class Running:
    area_id: int
    percent: int = 0


class Downloads:
    def __init__( self , app_dir: Path , on_change: Callable[ [] , None ] ) -> None:
        self.app_dir = Path( app_dir )
        self.on_change = on_change
        self._lock = threading.Lock()
        self._running: Running | None = None
        self._process: subprocess.Popen[ str ] | None = None
        self._closed = False
        # Why an area's last download failed, until it is tried again.
        self._errors: dict[ int , str ] = {}

    def rows( self ) -> list[ dict[ str , Any ] ]:
        with closing( connect( self.app_dir ) ) as connection:
            found = connection.execute( "SELECT id, name, batch, release, places, finished_at FROM areas ORDER BY name" ).fetchall()
        with self._lock:
            running , errors = self._running , dict( self._errors )
        return [ {
            "id": area_id , "name": name , "ready": batch > 0 , "release": release , "places": places , "finished_at": finished ,
            "downloading": running is not None and running.area_id == area_id ,
            "percent": running.percent if running is not None and running.area_id == area_id else 0 ,
            "error": errors.get( area_id , "" ) ,
        } for area_id , name , batch , release , places , finished in found ]

    def estimate( self , area: Area , max_mb: int ) -> float:
        """How many MB downloading area would fetch. Takes a few seconds."""
        process = self._start( { "bbox": _bbox( area ) , "max_mb": max_mb } )
        try:
            said , _ = process.communicate( timeout=ESTIMATE_TIMEOUT )
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise ProviderError( "Overture Maps took too long to answer" ) from None
        last = _last( said )
        if not last.get( "done" ):
            raise ProviderError( last.get( "error" ) or "the size could not be worked out" )
        return float( last[ "megabytes" ] )

    def add( self , area: Area , max_mb: int ) -> int:
        """Start downloading a new area, or one with the same box again."""
        with self._lock:
            self._refuse_if_busy()
            with closing( connect( self.app_dir ) ) as connection:
                same = connection.execute( "SELECT id FROM areas WHERE south = ? AND west = ? AND north = ? AND east = ?" , tuple( _bbox( area ) ) ).fetchone()
                if same is None:
                    same = ( connection.execute( "INSERT INTO areas ( name, south, west, north, east ) VALUES ( ?, ?, ?, ?, ? )" , ( area.name , *_bbox( area ) ) ).lastrowid , )
                    connection.commit()
            self._begin( same[ 0 ] , _bbox( area ) , max_mb )
        self.on_change()
        return same[ 0 ]

    def refresh( self , area_id: int , max_mb: int ) -> bool:
        """Download an area again. False if there is no such area."""
        with self._lock:
            self._refuse_if_busy()
            with closing( connect( self.app_dir ) ) as connection:
                row = connection.execute( "SELECT south, west, north, east FROM areas WHERE id = ?" , ( area_id , ) ).fetchone()
            if row is None:
                return False
            self._begin( area_id , list( row ) , max_mb )
        self.on_change()
        return True

    def remove( self , area_id: int ) -> bool:
        with self._lock:
            # SQLite has one writer, and a running download is it.
            self._refuse_if_busy()
            with closing( connect( self.app_dir ) ) as connection:
                row = connection.execute( "SELECT batch FROM areas WHERE id = ?" , ( area_id , ) ).fetchone()
                if row is None:
                    return False
                if row[ 0 ]:
                    delete_batch( connection , row[ 0 ] )
                connection.execute( "DELETE FROM areas WHERE id = ?" , ( area_id , ) )
                connection.commit()
                connection.execute( "VACUUM" )
            self._errors.pop( area_id , None )
        self.on_change()
        return True

    def close( self ) -> None:
        """The server is stopping: so does the download. What it had is
        cleared away when the next one starts."""
        with self._lock:
            self._closed = True
            if self._process is not None:
                self._process.terminate()

    def _refuse_if_busy( self ) -> None:
        if self._running is not None or self._closed:
            raise BusyError()

    def _start( self , job: dict[ str , Any ] ) -> subprocess.Popen[ str ]:
        process = subprocess.Popen( [ sys.executable , "-m" , "app.places.download" ] , cwd=ROOT , text=True , stdin=subprocess.PIPE , stdout=subprocess.PIPE )
        assert process.stdin is not None
        process.stdin.write( json.dumps( job ) + "\n" )
        process.stdin.flush()
        return process

    def _begin( self , area_id: int , bbox: list[ float ] , max_mb: int ) -> None:
        self._errors.pop( area_id , None )
        self._process = self._start( { "app_dir": str( self.app_dir ) , "bbox": bbox , "max_mb": max_mb , "area_id": area_id } )
        self._running = Running( area_id )
        threading.Thread( target=self._follow , args=( self._process , self._running ) , name="overture-download" , daemon=True ).start()

    def _follow( self , process: subprocess.Popen[ str ] , running: Running ) -> None:
        assert process.stdout is not None
        last: dict[ str , Any ] = {}
        for line in process.stdout:
            last = _last( line ) or last
            if "percent" in last and last[ "percent" ] != running.percent:
                running.percent = int( last[ "percent" ] )
                self.on_change()
        code = process.wait()
        with self._lock:
            if not last.get( "done" ):
                self._errors[ running.area_id ] = last.get( "error" ) or f"the download stopped early (exit {code})"
            self._running = self._process = None
        self.on_change()


def _bbox( area: Area ) -> list[ float ]:
    return [ area.south , area.west , area.north , area.east ]


def _last( text: str ) -> dict[ str , Any ]:
    """The last JSON line of text, or {}."""
    for line in reversed( text.splitlines() ):
        try:
            value = json.loads( line )
        except ValueError:
            continue
        if isinstance( value , dict ):
            return value
    return {}
