"""The owner's "Downloaded areas" card: places from Overture Maps kept on this
server (app/places/downloads.py). The whole server's, for every instance."""
from __future__ import annotations

from typing import Annotated , ClassVar

import msgspec
from msgspec import Meta
from starlette.requests import Request

from app.apidocs import OWNER , PATH , NoInput , Reply , route
from app.apidocs import Request as RequestType
from app.core.logs import KIND_ADMIN
from app.places.base import ProviderError
from app.places.downloads import BusyError , Downloads
from app.routes.helpers import Refused , get_config
from app.routes.logs import audit
from app.routes.places import find_area


def _downloads( request: Request ) -> Downloads:
    return request.app.state.downloads


class PlaceArea( Reply ):
    api_name: ClassVar[ str ] = "PlaceArea"
    id: int
    name: str
    ready: Annotated[ bool , Meta( description="Whether it can be searched: it has finished downloading at least once." ) ]
    release: Annotated[ str , Meta( description="The Overture Maps release it came from." ) ]
    places: int
    finished_at: Annotated[ str , Meta( description="When it was last downloaded, or empty." ) ]
    downloading: bool
    percent: int
    error: Annotated[ str , Meta( description="Why its last download failed, or empty." ) ]


class PlaceAreas( Reply ):
    areas: list[ PlaceArea ]


def _list( request: Request ) -> PlaceAreas:
    return PlaceAreas( areas=msgspec.convert( _downloads( request ).rows() , list[ PlaceArea ] ) )


@route( "GET /api/owner/place-areas" , summary="Downloaded areas" , tag="Owner" , role=OWNER ,
        description="The areas whose places are kept on this server, with any download under way." )
def list_place_areas( request: Request , body: NoInput ) -> PlaceAreas:
    return _list( request )


class AreaName( RequestType ):
    area: Annotated[ str , Meta( min_length=2 , max_length=200 , description="\"Dayton, OH\" or \"Ohio\"." , extra={ "error": "name an area, such as Dayton, OH" } ) ]


class AreaEstimate( Reply ):
    name: str
    megabytes: Annotated[ float , Meta( description="About how much would be fetched." ) ]


def _find( request: Request , text: str ):
    places = get_config( request ).file.places
    return find_area( places.geocoder_url , text.strip() , places.timeout_seconds ) , places.download_max_mb


@route(
    "POST /api/owner/place-areas/estimate" , summary="Size of an area's download" , tag="Owner" , role=OWNER , errors=( 404 , 424 ) ,
    description="Finds the area and works out how much downloading it would fetch, without downloading it." ,
)
def estimate_place_area( request: Request , body: AreaName ) -> AreaEstimate:
    area , limit = _find( request , body.area )
    try:
        return AreaEstimate( name=area.name , megabytes=_downloads( request ).estimate( area , limit ) )
    except ProviderError as error:
        raise Refused( 424 , f"Overture Maps: {error}." ) from None


BUSY = "Another area is downloading. Wait for it to finish."


@route(
    "POST /api/owner/place-areas" , summary="Download an area" , tag="Owner" , role=OWNER , status=202 , errors=( 404 , 409 , 424 ) ,
    description="Starts fetching the area's places and answers at once; the list shows how far it is. One download runs at a time." ,
)
def add_place_area( request: Request , body: AreaName ) -> PlaceAreas:
    area , limit = _find( request , body.area )
    try:
        _downloads( request ).add( area , limit )
    except BusyError:
        raise Refused( 409 , BUSY ) from None
    audit( request , KIND_ADMIN , "place area download started" , { "area": area.name } )
    return _list( request )


class OneArea( RequestType ):
    area_id: Annotated[ int , PATH ]


@route(
    "POST /api/owner/place-areas/{area_id}/refresh" , summary="Download an area again" , tag="Owner" , role=OWNER , status=202 , errors=( 404 , 409 ) ,
    description="Fetches the area from the newest Overture Maps release. The places it has stay searchable until it finishes." ,
)
def refresh_place_area( request: Request , body: OneArea ) -> PlaceAreas:
    try:
        known = _downloads( request ).refresh( body.area_id , get_config( request ).file.places.download_max_mb )
    except BusyError:
        raise Refused( 409 , BUSY ) from None
    if not known:
        raise Refused( 404 , "That area is not here any more." )
    audit( request , KIND_ADMIN , "place area refresh started" , { "area_id": body.area_id } )
    return _list( request )


@route(
    "POST /api/owner/place-areas/{area_id}/delete" , summary="Remove a downloaded area" , tag="Owner" , role=OWNER , errors=( 404 , 409 ) ,
    description="Deletes the area's places from this server. Downloading it again brings them back." ,
)
def delete_place_area( request: Request , body: OneArea ) -> PlaceAreas:
    try:
        known = _downloads( request ).remove( body.area_id )
    except BusyError:
        raise Refused( 409 , BUSY ) from None
    if not known:
        raise Refused( 404 , "That area is not here any more." )
    audit( request , KIND_ADMIN , "place area removed" , { "area_id": body.area_id } )
    return _list( request )
