"""How one person searches: which provider, how close together the landmarks
must be, and the units distances are shown in. Kept on the account, so it
follows them to every browser.

Distances are always stored and sent in meters. Units only decide which
distances are offered and how they read."""
from __future__ import annotations

from app.core.db import BUCKET_USERS , Record , Store
from app.models.user_data import register_user_data_not_copied

METRIC = "metric"
STANDARD = "standard"
# What the Search screen offers, in meters; any other from MIN_DISTANCE to
# MAX_DISTANCE can be typed there. The standard ones are 50, 100, 250,
# 500, 750 and 1000 feet, then 1/4, 1/2, 3/4, 1, 2, 3 and 5 miles.
DISTANCES = {
    METRIC: ( 25 , 50 , 100 , 150 , 200 , 300 , 500 , 750 , 1000 , 1500 , 2000 , 3000 , 5000 , 10000 ) ,
    STANDARD: ( 15 , 30 , 76 , 152 , 229 , 305 , 402 , 805 , 1207 , 1609 , 3219 , 4828 , 8047 ) ,
}
MIN_DISTANCE = 10
MAX_DISTANCE = 10000
DEFAULT_DISTANCE = 200

PROVIDER_FIELD = "place_provider"
DISTANCE_FIELD = "place_distance"
UNITS_FIELD = "place_units"

register_user_data_not_copied( "place_search" , "each person chooses their own search provider" )


def get( store: Store , user_id: int ) -> tuple[ str , int ]:
    """( provider id , "" if none was chosen ; distance in meters )."""
    record = store.get( BUCKET_USERS , user_id ) or {}
    chosen = record.get( DISTANCE_FIELD )
    return str( record.get( PROVIDER_FIELD , "" ) ) , chosen if isinstance( chosen , int ) and MIN_DISTANCE <= chosen <= MAX_DISTANCE else DEFAULT_DISTANCE


def save( store: Store , user_id: int , provider: str , distance: int ) -> bool:
    """False if there is no such account."""

    def mutate( record: Record ) -> None:
        record[ PROVIDER_FIELD ] = provider
        record[ DISTANCE_FIELD ] = distance

    return store.update_value( BUCKET_USERS , user_id , mutate ) is not None


def get_units( store: Store , user_id: int ) -> str:
    units = ( store.get( BUCKET_USERS , user_id ) or {} ).get( UNITS_FIELD )
    return units if units in DISTANCES else METRIC


def save_units( store: Store , user_id: int , units: str ) -> bool:
    """False if there is no such account."""

    def mutate( record: Record ) -> None:
        record[ UNITS_FIELD ] = units

    return store.update_value( BUCKET_USERS , user_id , mutate ) is not None
