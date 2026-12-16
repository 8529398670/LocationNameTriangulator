"""SerpApi's Google Maps results: https://serpapi.com/google-maps-api
One request is one search of the plan's monthly allowance, so only the first
page is asked for."""
from __future__ import annotations

import math

from app.places.base import Area , Ask , Found , Place , ProviderError , query , request_json

PAGE_SIZE = 20


def search( text: str , area: Area , ask: Ask ) -> Found:
    lat , lon = area.center
    # The zoom at which the area about fills a screen.
    span = max( area.north - area.south , ( area.east - area.west ) * math.cos( math.radians( lat ) ) , 0.005 )
    zoom = min( 17 , max( 3 , round( math.log2( 720 / span ) ) ) )
    params = query( { "engine": "google_maps" , "type": "search" , "q": text , "ll": f"@{lat:.6f},{lon:.6f},{zoom}z" , "api_key": ask.key } )
    answer = request_json( f"https://serpapi.com/search.json?{params}" , timeout=ask.timeout )
    rows = answer.get( "local_results" )
    if rows is None:
        # One exact match comes back on its own.
        rows = [ answer[ "place_results" ] ] if isinstance( answer.get( "place_results" ) , dict ) else []
    if not rows and answer.get( "error" ) and "any results" not in str( answer[ "error" ] ):
        raise ProviderError( str( answer[ "error" ] )[ :200 ] )
    places = []
    for raw in rows:
        spot = raw.get( "gps_coordinates" ) or {}
        if "latitude" in spot and "longitude" in spot:
            places.append( Place( str( raw.get( "place_id" ) or raw.get( "data_id" ) or "" ) , str( raw.get( "title" , "" ) ) ,
                                  str( raw.get( "address" , "" ) ) , float( spot[ "latitude" ] ) , float( spot[ "longitude" ] ) ,
                                  google_place_id=str( raw.get( "place_id" ) or "" ) ) )
    return Found( places , limited=len( rows ) >= PAGE_SIZE )
