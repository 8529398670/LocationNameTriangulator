"""Search providers' API keys (app/places).

Two kinds, both entered on the Account screen:
- shared keys, set by the owner for everyone, in config.yaml's provider_keys
  section (which no screen shows, and which is never committed);
- each person's own keys, on their user record, sealed with the "providers"
  subkey of their database's root key on top of the record's own encryption.

Which one a search uses is the owner's policy, per provider: "shared" lets
everyone use the owner's key when they have none of their own, "own" makes
everyone but the owner bring one. Someone's own key always wins. The policy is
the whole server's, so it is kept in control.db.

No route ever sends a key back: the screens see whether one is set and its
last four characters."""
from __future__ import annotations

from typing import Any

from app.core import encryption
from app.core.db import BUCKET_META , BUCKET_USERS , Record , Store
from app.models.user_data import register_user_data_not_copied

# The providers that need a key: config.yaml's provider_keys has one each.
KEYED = ( "google" , "tomtom" , "mapbox" , "serpapi" )
FIELD_PREFIX = "provider_key_"
MAX_KEY_LENGTH = 400

POLICY_KEY = "provider_key_policy"
SHARED = "shared"
OWN = "own"

YOURS = "yours"

# For sealed.py: a key rotation re-seals these.
SEALED_USER_FIELDS: dict[ str , str ] = { FIELD_PREFIX + name: encryption.PURPOSE_PROVIDERS for name in KEYED }

register_user_data_not_copied( "provider_keys" , "search provider keys are secrets: each person adds their own" )


def _subkey( store: Store ) -> str:
    return encryption.subkey( store.root , encryption.PURPOSE_PROVIDERS )


def shared_keys( file: Any ) -> dict[ str , str ]:
    """The owner's, from config.yaml (a config.File)."""
    return { name: key for name in KEYED if ( key := getattr( file.provider_keys , name ) ) }


def user_keys( store: Store , user_id: int ) -> dict[ str , str ]:
    record = store.get( BUCKET_USERS , user_id ) or {}
    keys = {}
    for name in KEYED:
        sealed = record.get( FIELD_PREFIX + name , "" )
        if not sealed:
            continue
        try:
            keys[ name ] = encryption.xchacha_decrypt_string( _subkey( store ) , sealed )
        except encryption.CipherTextError:
            continue
    return keys


def set_user_key( store: Store , user_id: int , name: str , key: str ) -> bool:
    """False if there is no such account."""
    sealed = encryption.xchacha_encrypt_string( _subkey( store ) , key )

    def mutate( record: Record ) -> None:
        record[ FIELD_PREFIX + name ] = sealed

    return store.update_value( BUCKET_USERS , user_id , mutate ) is not None


def delete_user_key( store: Store , user_id: int , name: str ) -> bool:
    """False if there was none."""
    found = False

    def mutate( record: Record ) -> None:
        nonlocal found
        found = record.pop( FIELD_PREFIX + name , None ) is not None

    store.update_value( BUCKET_USERS , user_id , mutate )
    return found


def get_policy( control: Store ) -> dict[ str , str ]:
    """Provider id -> "shared" (the default) or "own"."""
    saved = ( control.get( BUCKET_META , POLICY_KEY ) or {} ).get( "providers" ) or {}
    return { name: OWN if saved.get( name ) == OWN else SHARED for name in KEYED }


def set_policy( control: Store , name: str , mode: str ) -> None:
    def mutate( record: Record ) -> None:
        record[ "providers" ] = { **( record.get( "providers" ) or {} ) , name: mode }

    if control.update_value( BUCKET_META , POLICY_KEY , mutate ) is None:
        control.put( BUCKET_META , POLICY_KEY , { "providers": { name: mode } } )


def effective( shared: dict[ str , str ] , own: dict[ str , str ] , policy: dict[ str , str ] , is_owner: bool ) -> tuple[ dict[ str , str ] , dict[ str , str ] ]:
    """The key each provider is asked with for one person, and whose it is
    ("yours" or "shared"). The owner always has the shared keys."""
    keys: dict[ str , str ] = {}
    origin: dict[ str , str ] = {}
    for name in KEYED:
        if own.get( name ):
            keys[ name ] , origin[ name ] = own[ name ] , YOURS
        elif shared.get( name ) and ( is_owner or policy[ name ] == SHARED ):
            keys[ name ] , origin[ name ] = shared[ name ] , SHARED
    return keys , origin


def hint( key: str ) -> str:
    """What a screen may show of a key."""
    return "…" + key[ -4: ] if len( key ) >= 12 else ""
