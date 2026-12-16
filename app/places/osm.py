"""OpenStreetMap, through Overpass API servers (places.overpass_urls). A
common kind of place ("coffee shop") is looked up by its OpenStreetMap tags;
anything else by name or brand. Answers are kept for an hour, as the public
servers ask."""
from __future__ import annotations

import json
import re
import threading
import time
from collections import OrderedDict

from app.places.base import Area , Ask , Found , Place , ProviderError , request_json

LIMIT = 200
CACHE_SECONDS = 3600
CACHE_SIZE = 200

# What people call a kind of place -> its tags.
KINDS: dict[ str , tuple[ str , ... ] ] = {
    "coffee shop": ( "amenity=cafe" , "shop=coffee" ) , "cafe": ( "amenity=cafe" , ) , "coffee": ( "amenity=cafe" , "shop=coffee" ) ,
    "restaurant": ( "amenity=restaurant" , ) , "fast food": ( "amenity=fast_food" , ) , "bar": ( "amenity=bar" , "amenity=pub" ) , "pub": ( "amenity=pub" , ) ,
    "gas station": ( "amenity=fuel" , ) , "gas": ( "amenity=fuel" , ) , "pharmacy": ( "amenity=pharmacy" , ) , "drug store": ( "amenity=pharmacy" , "shop=chemist" ) ,
    "bank": ( "amenity=bank" , ) , "atm": ( "amenity=atm" , ) , "church": ( "amenity=place_of_worship" , ) , "school": ( "amenity=school" , ) ,
    "library": ( "amenity=library" , ) , "hospital": ( "amenity=hospital" , ) , "post office": ( "amenity=post_office" , ) , "police station": ( "amenity=police" , ) ,
    "fire station": ( "amenity=fire_station" , ) , "parking": ( "amenity=parking" , ) , "car wash": ( "amenity=car_wash" , ) , "cinema": ( "amenity=cinema" , ) ,
    "movie theater": ( "amenity=cinema" , ) , "dentist": ( "amenity=dentist" , ) , "doctor": ( "amenity=doctors" , "amenity=clinic" ) ,
    "grocery store": ( "shop=supermarket" , "shop=grocery" ) , "supermarket": ( "shop=supermarket" , ) , "convenience store": ( "shop=convenience" , ) ,
    "bakery": ( "shop=bakery" , ) , "liquor store": ( "shop=alcohol" , ) , "hair salon": ( "shop=hairdresser" , ) , "barber": ( "shop=hairdresser" , ) ,
    "laundromat": ( "shop=laundry" , ) , "hardware store": ( "shop=hardware" , "shop=doityourself" ) , "dollar store": ( "shop=variety_store" , ) ,
    "hotel": ( "tourism=hotel" , ) , "motel": ( "tourism=motel" , ) , "museum": ( "tourism=museum" , ) , "park": ( "leisure=park" , ) ,
    "playground": ( "leisure=playground" , ) , "gym": ( "leisure=fitness_centre" , ) , "bus stop": ( "highway=bus_stop" , ) , "water tower": ( "man_made=water_tower" , ) ,
}

_lock = threading.Lock()
# The public servers give one address two queries at a time, so this server
# sends one.
_turn = threading.Lock()
# The server that answered last is asked first.
_working = ""
_cache: OrderedDict[ tuple , tuple[ float , Found ] ] = OrderedDict()


def _clauses( text: str ) -> list[ str ]:
    word = " ".join( text.lower().split() )
    tags = KINDS.get( word ) or KINDS.get( word.removesuffix( "s" ) ) or ()
    clauses = []
    for tag in tags:
        name , _ , value = tag.partition( "=" )
        clauses.append( f'nwr["{name}"="{value}"]' )
    # Letters that end a word may be followed by 's or s: Wendys, Wendy's.
    pattern = re.sub( r"([^\w\s])" , r"\\\1" , re.sub( r"['’]" , "" , word ) )
    pattern = re.sub( r"s\b" , "'?s" , pattern )
    # json.dumps quotes and escapes it as an Overpass string.
    quoted = json.dumps( pattern , ensure_ascii=False )
    return clauses + [ f'nwr["name"~{quoted},i]' , f'nwr["brand"~{quoted},i]' ]


def _address( tags: dict[ str , str ] ) -> str:
    street = " ".join( part for part in ( tags.get( "addr:housenumber" , "" ) , tags.get( "addr:street" , "" ) ) if part )
    return ", ".join( part for part in ( street , tags.get( "addr:city" , "" ) , tags.get( "addr:state" , "" ) ) if part )


def _ask( script: str , ask: Ask ) -> list[ dict ]:
    global _working
    with _turn:
        for url in sorted( ask.overpass_urls , key=lambda url: url != _working ):
            try:
                answer = request_json( url , form={ "data": script } , timeout=ask.timeout )
            except ProviderError:
                continue
            # A query cut short answers 200 with a remark and part of the rows.
            if "error" in str( answer.get( "remark" , "" ) ):
                continue
            _working = url
            return answer.get( "elements" , [] )
        raise ProviderError( "its public servers are busy; try again soon, or pick another provider" )


def search( text: str , area: Area , ask: Ask ) -> Found:
    box = f"({area.south:.6f},{area.west:.6f},{area.north:.6f},{area.east:.6f})"
    marker = ( ask.overpass_urls , text.lower() , box )
    with _lock:
        hit = _cache.get( marker )
        if hit and time.time() - hit[ 0 ] < CACHE_SECONDS:
            return hit[ 1 ]
    script = f"[out:json][timeout:{int( ask.timeout )}];({''.join( clause + box + ';' for clause in _clauses( text ) )});out center {LIMIT};"
    rows = _ask( script , ask )
    places = []
    for raw in rows:
        spot = raw.get( "center" ) or raw
        tags = raw.get( "tags" ) or {}
        # A road named after something is not the thing itself.
        if "lat" not in spot or "lon" not in spot or tags.get( "highway" ) not in ( None , "bus_stop" ):
            continue
        name = tags.get( "name" ) or tags.get( "brand" ) or text
        places.append( Place( f"{raw.get( 'type' )}/{raw.get( 'id' )}" , name , _address( tags ) , float( spot[ "lat" ] ) , float( spot[ "lon" ] ) ) )
    found = Found( places , limited=len( rows ) >= LIMIT )
    with _lock:
        _cache[ marker ] = ( time.time() , found )
        while len( _cache ) > CACHE_SIZE:
            _cache.popitem( last=False )
    return found
