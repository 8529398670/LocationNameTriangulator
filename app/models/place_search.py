"""How one person searches: which provider, and how close together the
landmarks must be. Kept on the account, so it follows them to every browser."""
from __future__ import annotations

from app.core.db import BUCKET_USERS , Record , Store
from app.models.user_data import register_user_data_not_copied

DISTANCES = ( 50 , 100 , 200 , 300 , 500 , 2000 )
DEFAULT_DISTANCE = 200

PROVIDER_FIELD = "place_provider"
DISTANCE_FIELD = "place_distance"

register_user_data_not_copied( "place_search" , "each person chooses their own search provider" )


def get( store: Store , user_id: int ) -> tuple[ str , int ]:
    """( provider id , "" if none was chosen ; distance in meters )."""
    record = store.get( BUCKET_USERS , user_id ) or {}
    chosen = record.get( DISTANCE_FIELD )
    return str( record.get( PROVIDER_FIELD , "" ) ) , chosen if chosen in DISTANCES else DEFAULT_DISTANCE


def save( store: Store , user_id: int , provider: str , distance: int ) -> bool:
    """False if there is no such account."""

    def mutate( record: Record ) -> None:
        record[ PROVIDER_FIELD ] = provider
        record[ DISTANCE_FIELD ] = distance

    return store.update_value( BUCKET_USERS , user_id , mutate ) is not None
