"""Places downloaded from Overture Maps (app/places/download.py fetches them),
searched on this server.

They sit in one SQLite file for the whole server, <app dir>/places/overture.db.
It is public data that can be fetched again, so unlike everything else here it
is not encrypted and not in backups.

Each area's places carry the area's current batch number. A refresh writes a
new batch beside the old one and swaps at the end, so a search never sees half
an area, and one cut short changes nothing."""
from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from app.places.base import Area , Ask , Found , Place , ProviderError

# The most one landmark may match before the rest are left out.
LIMIT = 3000

SCHEMA = """
CREATE TABLE IF NOT EXISTS areas (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL,
    south REAL NOT NULL, west REAL NOT NULL, north REAL NOT NULL, east REAL NOT NULL,
    batch INTEGER NOT NULL DEFAULT 0, release TEXT NOT NULL DEFAULT '', places INTEGER NOT NULL DEFAULT 0, finished_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS places (
    id INTEGER PRIMARY KEY, batch INTEGER NOT NULL, overture_id TEXT NOT NULL,
    name TEXT NOT NULL, address TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS places_batch ON places ( batch );
CREATE VIRTUAL TABLE IF NOT EXISTS places_text USING fts5 ( name, brand, kind, tokenize = 'porter unicode61' );
"""


def database_path( app_dir: Path ) -> Path:
    return Path( app_dir ) / "places" / "overture.db"


def connect( app_dir: Path ) -> sqlite3.Connection:
    path = database_path( app_dir )
    path.parent.mkdir( mode=0o700 , parents=True , exist_ok=True )
    connection = sqlite3.connect( path , timeout=30 )
    connection.execute( "PRAGMA journal_mode = WAL" )
    connection.executescript( SCHEMA )
    return connection


def plain( text: str ) -> str:
    """Text as it is indexed and looked up: Wendy's and Wendys are one word."""
    return re.sub( r"[\W_]+" , " " , re.sub( r"['’]" , "" , text ) ).strip()


def delete_batch( connection: sqlite3.Connection , batch: int ) -> None:
    connection.execute( "DELETE FROM places_text WHERE rowid IN ( SELECT id FROM places WHERE batch = ? )" , ( batch , ) )
    connection.execute( "DELETE FROM places WHERE batch = ?" , ( batch , ) )


def search( text: str , area: Area , ask: Ask ) -> Found:
    words = plain( text ).split()
    if not database_path( ask.app_dir ).exists():
        raise ProviderError( "nothing has been downloaded yet; ask the owner, or pick another provider" )
    with closing( connect( ask.app_dir ) ) as connection:
        # Only areas that have finished at least once.
        ready = connection.execute( "SELECT batch, south, west, north, east FROM areas WHERE batch > 0" ).fetchall()
        overlapping = [ row for row in ready if row[ 1 ] <= area.north and row[ 3 ] >= area.south and row[ 2 ] <= area.east and row[ 4 ] >= area.west ]
        if not overlapping:
            raise ProviderError( "that area has not been downloaded; ask the owner, or pick another provider" )
        if not words:
            return Found( [] )
        batches = ",".join( str( int( row[ 0 ] ) ) for row in overlapping )
        rows = connection.execute(
            f"SELECT p.overture_id, p.name, p.address, p.lat, p.lon FROM places_text t JOIN places p ON p.id = t.rowid "  # noqa: S608 -- batches are integers
            f"WHERE places_text MATCH ? AND p.batch IN ( {batches} ) AND p.lat BETWEEN ? AND ? AND p.lon BETWEEN ? AND ? ORDER BY t.rank LIMIT ?" ,
            ( " ".join( f'"{word}"' for word in words ) , area.south , area.north , area.west , area.east , LIMIT + 1 ) ,
        ).fetchall()
    # Where two downloaded areas overlap, a place is in both.
    places = { row[ 0 ]: Place( *row ) for row in rows[ :LIMIT ] }
    covered = any( Area( *row[ 1: ] ).covers( area ) for row in overlapping )
    return Found( list( places.values() ) , limited=len( rows ) > LIMIT or not covered )
