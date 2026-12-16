"""The Search screen: things you can see, and the spots where they are close
together. The area, the landmarks and where someone is travel in the body of a
POST, so none of it lands in an address or a log."""
from __future__ import annotations

import concurrent.futures
from typing import Annotated , ClassVar , Literal

from msgspec import Meta
from starlette.requests import Request

from app.apidocs import NoInput , Reply , route
from app.apidocs import Request as RequestType
from app.core.security import actor_from
from app.models import place_search
from app.places import areas , triangulate
from app.places.access import Access , access_for , ask_for
from app.places.base import Area , Found , Place , ProviderError
from app.places.providers import DOWNLOADED , OSM , PROVIDERS
from app.routes.helpers import Refused , get_config , get_store

MAX_LANDMARKS = 8

ProviderID = Literal[ "google" , "tomtom" , "mapbox" , "serpapi" , "osm" , "downloaded" ]
Distance = Annotated[ int , Meta( ge=place_search.MIN_DISTANCE , le=place_search.MAX_DISTANCE ) ]
Units = Literal[ "metric" , "standard" ]

# Landmarks are looked up side by side, so a search takes as long as its
# slowest one.
_pool = concurrent.futures.ThreadPoolExecutor( max_workers=12 , thread_name_prefix="place-search" )


class SearchProvider( Reply ):
    api_name: ClassVar[ str ] = "SearchProvider"
    id: str
    name: str
    usable: Annotated[ bool , Meta( description="Whether you can search with it now: it needs no key, or there is one you may use." ) ]
    allowance: Annotated[ str , Meta( description="What it gives, and what a search spends." ) ]


class DistanceChoices( Reply ):
    api_name: ClassVar[ str ] = "DistanceChoices"
    metric: Annotated[ list[ int ] , Meta( description="Round numbers of meters and kilometers." ) ]
    standard: Annotated[ list[ int ] , Meta( description="Round numbers of feet and miles, to the nearest meter." ) ]


class SearchOptions( Reply ):
    provider: Annotated[ str , Meta( description="The provider your searches use: your choice, or the first usable one." ) ]
    distance: Annotated[ int , Meta( description="How close together the landmarks must be, in meters." ) ]
    units: Annotated[ Units , Meta( description="The units distances are shown to you in: meters and kilometers, or feet and miles." ) ]
    distances: Annotated[ DistanceChoices , Meta( description="The distances the Search screen offers for each units, in meters." ) ]
    min_distance: Annotated[ int , Meta( description="The shortest distance you may choose, in meters. Any whole number from here to max_distance is allowed, not only the offered ones." ) ]
    max_distance: Annotated[ int , Meta( description="The longest distance you may choose, in meters." ) ]
    max_landmarks: int
    providers: list[ SearchProvider ]


def _provider( access: Access , chosen: str ) -> str:
    if chosen in PROVIDERS and access.usable( chosen ):
        return chosen
    return next( ( name for name in PROVIDERS if access.usable( name ) and name != DOWNLOADED ) , OSM )


def _options( request: Request ) -> SearchOptions:
    access = access_for( request )
    store , user_id = get_store( request ) , actor_from( request ).user.id
    chosen , apart = place_search.get( store , user_id )
    return SearchOptions(
        provider=_provider( access , chosen ) , distance=apart , units=place_search.get_units( store , user_id ) ,
        distances=DistanceChoices( **{ units: list( offered ) for units , offered in place_search.DISTANCES.items() } ) ,
        min_distance=place_search.MIN_DISTANCE , max_distance=place_search.MAX_DISTANCE , max_landmarks=MAX_LANDMARKS ,
        providers=[ SearchProvider( id=p.id , name=p.name , usable=access.usable( p.id ) , allowance=p.allowance ) for p in PROVIDERS.values() ] ,
    )


@route(
    "GET /api/places/options" , summary="Search providers and your choice" , tag="Places" ,
    description="Every search provider, which of them you can use, the provider and distance your searches start with, and your units." ,
    mcp="place_search_options" , read_only=True ,
)
def search_options( request: Request , body: NoInput ) -> SearchOptions:
    return _options( request )


class SetPlaceSearch( RequestType ):
    provider: ProviderID
    distance: Annotated[ Distance , Meta( description="In meters." ) ]


@route(
    "POST /api/account/place-search" , summary="Choose how you search" , tag="Account" ,
    description="Saves the search provider and distance your searches start with." ,
    mcp="set_place_search" ,
)
def set_place_search( request: Request , body: SetPlaceSearch ) -> SearchOptions:
    if not place_search.save( get_store( request ) , actor_from( request ).user.id , body.provider , body.distance ):
        raise Refused.internal( "place search: the signed-in account has no record" )
    return _options( request )


class SetUnits( RequestType ):
    units: Annotated[ Units , Meta( description="metric is meters and kilometers; standard is feet and miles." ) ]


@route(
    "POST /api/account/units" , summary="Choose your units" , tag="Account" ,
    description="Saves the units distances are shown to you in. The API itself always takes and gives meters." ,
    mcp="set_units" ,
)
def set_units( request: Request , body: SetUnits ) -> SearchOptions:
    if not place_search.save_units( get_store( request ) , actor_from( request ).user.id , body.units ):
        raise Refused.internal( "units: the signed-in account has no record" )
    return _options( request )


class SearchPlaces( RequestType ):
    landmarks: Annotated[ list[ Annotated[ str , Meta( min_length=1 , max_length=100 ) ] ] , Meta(
        min_length=1 , max_length=MAX_LANDMARKS , description="What you can see, each a name or a kind of place: \"Walgreens\", \"coffee shop\"." ,
        extra={ "error": "give 1 to 8 landmarks, each up to 100 characters" } ) ]
    area: Annotated[ str , Meta( max_length=200 , description="Where to look: \"Dayton, OH\", an address, or \"lat, lon\". Leave it out when giving lat and lon." ) ] = ""
    lat: Annotated[ float , Meta( ge=-90 , le=90 , description="With lon: look within about 5 km of this point instead of in area." ) ] | None = None
    lon: Annotated[ float , Meta( ge=-180 , le=180 ) ] | None = None
    distance: Annotated[ Distance | None , Meta( description="The farthest apart any two landmarks may be, in meters. Left out, your saved one." ) ] = None
    provider: Annotated[ ProviderID | None , Meta( description="Left out, your saved one." ) ] = None


class FoundPlace( Reply ):
    """One landmark's place at a spot."""

    api_name: ClassVar[ str ] = "FoundPlace"
    landmark: Annotated[ int , Meta( description="Which landmark it is, counting from 0 in the order they were sent." ) ]
    name: str
    address: str
    lat: float
    lon: float
    google_place_id: Annotated[ str , Meta( description="Google's id for the place, when the provider gives one; otherwise empty." ) ]


class FoundSpot( Reply ):
    api_name: ClassVar[ str ] = "FoundSpot"
    lat: Annotated[ float , Meta( description="The middle of the places there." ) ]
    lon: float
    spread: Annotated[ int , Meta( description="The farthest apart any two of its places are, in meters. 0 for a single landmark." ) ]
    places: list[ FoundPlace ]
    missing: Annotated[ list[ int ] , Meta( description="The landmarks not found there." ) ]


class LandmarkCount( Reply ):
    api_name: ClassVar[ str ] = "LandmarkCount"
    text: str
    found: Annotated[ int , Meta( description="Places matching it in the area." ) ]
    limited: Annotated[ bool , Meta( description="Whether the provider stopped at its limit, so some may be missing." ) ]


class SearchResults( Reply ):
    area: str
    provider: str
    provider_name: str
    credit: Annotated[ str , Meta( description="Show this with the results: the provider's terms ask for it." ) ]
    distance: int
    landmarks: list[ LandmarkCount ]
    spots: Annotated[ list[ FoundSpot ] , Meta( description="The likeliest first: most landmarks matched, then closest together. At most 20." ) ]


def _area( request: Request , body: SearchPlaces ) -> Area:
    if body.lat is not None and body.lon is not None:
        return areas.near( body.lat , body.lon )
    if not body.area.strip():
        raise Refused( 400 , "say where to look: an area, or lat and lon" , field="area" )
    places = get_config( request ).file.places
    return find_area( places.geocoder_url , body.area.strip() , places.timeout_seconds )


def find_area( geocoder_url: str , text: str , timeout: float ) -> Area:
    try:
        area = areas.find( geocoder_url , text , timeout )
    except ProviderError as error:
        raise Refused( 424 , f"The area could not be looked up: {error}" ) from None
    if area is None:
        raise Refused( 404 , "No area found with that name." , field="area" )
    return area


def _row( landmark: int , place: Place ) -> FoundPlace:
    return FoundPlace( landmark=landmark , name=place.name , address=place.address , lat=round( place.lat , 6 ) , lon=round( place.lon , 6 ) ,
                       google_place_id=place.google_place_id )


@route(
    "POST /api/places/search" , summary="Find where landmarks are close together" , tag="Places" ,
    description="Looks up each landmark in the area with one search provider, then finds the spots where they are within "
    "the distance of each other, the likeliest first. With one landmark, lists the places matching it." ,
    mcp="search_places" , read_only=True , errors=( 400 , 404 , 409 , 424 ) ,
)
def search_places( request: Request , body: SearchPlaces ) -> SearchResults:
    texts = [ " ".join( text.split() ) for text in body.landmarks ]
    if not all( texts ):
        raise Refused( 400 , "a landmark cannot be blank" , field="landmarks" )
    access = access_for( request )
    chosen , apart = place_search.get( get_store( request ) , actor_from( request ).user.id )
    provider = PROVIDERS[ body.provider or _provider( access , chosen ) ]
    if not access.usable( provider.id ):
        raise Refused( 409 , f"{provider.name} needs an API key: add yours on the Account screen, or pick another provider." , field="provider" )
    reach = body.distance or apart
    area = _area( request , body )
    ask = ask_for( request , access.keys.get( provider.id , "" ) )

    futures = [ _pool.submit( provider.search , text , area , ask ) for text in texts ]
    found: list[ Found ] = []
    try:
        for future in futures:
            found.append( future.result() )
    except ProviderError as error:
        for future in futures:
            future.cancel()
        raise Refused( 424 , f"{provider.name}: {error}." ) from None

    # Some providers answer a little beyond the box they were given.
    landmarks = [ triangulate.unique( triangulate.only_named( text , [ place for place in one.places if area.contains( place.lat , place.lon ) ] ) )
                  for text , one in zip( texts , found ) ]
    if len( landmarks ) == 1:
        spots = [ FoundSpot( lat=round( p.lat , 6 ) , lon=round( p.lon , 6 ) , spread=0 , places=[ _row( 0 , p ) ] , missing=[] )
                  for p in landmarks[ 0 ][ :triangulate.MAX_SPOTS ] ]
    else:
        spots = []
        for spot in triangulate.find_spots( landmarks , reach ):
            lat , lon = spot.center
            there = { index for index , _ in spot.matches }
            spots.append( FoundSpot(
                lat=round( lat , 6 ) , lon=round( lon , 6 ) , spread=round( spot.spread ) , places=[ _row( index , place ) for index , place in spot.matches ] ,
                missing=[ index for index in range( len( texts ) ) if index not in there ] ,
            ) )
    return SearchResults(
        area=area.name , provider=provider.id , provider_name=provider.name , credit=provider.credit , distance=reach , spots=spots ,
        landmarks=[ LandmarkCount( text=text , found=len( places ) , limited=one.limited ) for text , places , one in zip( texts , landmarks , found ) ] ,
    )
