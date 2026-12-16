"""Mapbox Search Box, forward: https://docs.mapbox.com/api/search/search-box/
Ten places a request, so the area is asked for in four quarters."""
from __future__ import annotations

from app.places.base import Area , Ask , Found , Place , query , request_json

LIMIT = 10


def search( text: str , area: Area , ask: Ask ) -> Found:
    places: list[ Place ] = []
    limited = False
    for part in area.quarters():
        params = query( { "q": text , "limit": LIMIT , "types": "poi" , "bbox": f"{part.west},{part.south},{part.east},{part.north}" , "access_token": ask.key } )
        rows = request_json( f"https://api.mapbox.com/search/searchbox/v1/forward?{params}" , timeout=ask.timeout ).get( "features" , [] )
        limited = limited or len( rows ) >= LIMIT
        for raw in rows:
            about = raw.get( "properties" ) or {}
            spot = ( raw.get( "geometry" ) or {} ).get( "coordinates" ) or []
            if len( spot ) == 2:
                places.append( Place( str( about.get( "mapbox_id" , "" ) ) , str( about.get( "name" , "" ) ) ,
                                      str( about.get( "full_address" ) or about.get( "place_formatted" ) or "" ) , float( spot[ 1 ] ) , float( spot[ 0 ] ) ) )
    return Found( places , limited=limited )
