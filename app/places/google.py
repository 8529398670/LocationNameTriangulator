"""Google Places API (New), Text Search:
https://developers.google.com/maps/documentation/places/web-service/text-search
Twenty places a page, three pages at most, one billed request each. Nothing
is cached: Google's terms do not allow it."""
from __future__ import annotations

from typing import Any

from app.places.base import Area , Ask , Found , Place , request_json

URL = "https://places.googleapis.com/v1/places:searchText"
PAGE_SIZE = 20
MAX_PAGES = 3
FIELDS = "places.id,places.displayName,places.formattedAddress,places.location,nextPageToken"


def search( text: str , area: Area , ask: Ask ) -> Found:
    body: dict[ str , Any ] = {
        "textQuery": text ,
        "pageSize": PAGE_SIZE ,
        "locationRestriction": { "rectangle": {
            "low": { "latitude": area.south , "longitude": area.west } ,
            "high": { "latitude": area.north , "longitude": area.east } ,
        } } ,
    }
    places: list[ Place ] = []
    answered = 0
    for _ in range( MAX_PAGES ):
        answer = request_json( URL , body=body , headers={ "X-Goog-Api-Key": ask.key , "X-Goog-FieldMask": FIELDS } , timeout=ask.timeout )
        rows = answer.get( "places" , [] )
        answered += len( rows )
        for raw in rows:
            spot = raw.get( "location" ) or {}
            if "latitude" in spot and "longitude" in spot:
                place_id = str( raw.get( "id" , "" ) )
                places.append( Place( place_id , str( ( raw.get( "displayName" ) or {} ).get( "text" , "" ) ) ,
                                      str( raw.get( "formattedAddress" , "" ) ) , float( spot[ "latitude" ] ) , float( spot[ "longitude" ] ) , google_place_id=place_id ) )
        token = answer.get( "nextPageToken" )
        if not token:
            break
        body[ "pageToken" ] = token
    # Google stops at 60 without saying there was more.
    return Found( places , limited=answered >= PAGE_SIZE * MAX_PAGES )
