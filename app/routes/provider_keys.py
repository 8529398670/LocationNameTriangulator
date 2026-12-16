"""API keys for the search providers: each person's own, and the ones the owner
shares with everyone (app/models/provider_keys.py). Session only: a key never
goes back out, and an API key must not be able to swap one."""
from __future__ import annotations

from typing import Annotated , ClassVar , Literal

from msgspec import Meta
from starlette.requests import Request

from app.apidocs import OWNER , PATH , SESSION_ONLY , NoInput , Reply , route
from app.apidocs import Request as RequestType
from app.core.config import ConfigError
from app.core.logs import KIND_ADMIN
from app.core.security import actor_from
from app.models import provider_keys
from app.places.access import access_for , control_store
from app.places.providers import PROVIDERS
from app.routes.helpers import Refused , get_config , get_settings , get_store
from app.routes.logs import audit

KeyedProvider = Annotated[ Literal[ "google" , "tomtom" , "mapbox" , "serpapi" ] , PATH , Meta( description="The provider's id." ) ]
Policy = Annotated[ Literal[ "shared" , "own" ] , Meta( description="shared: people without their own key use the owner's. own: everyone but the owner brings their own." ) ]


class ProviderKey( Reply ):
    api_name: ClassVar[ str ] = "ProviderKey"
    id: str
    name: str
    allowance: str
    site: Annotated[ str , Meta( description="Where to get a key." ) ]
    key_set: Annotated[ bool , Meta( description="Whether you have your own key for it." ) ]
    key_hint: Annotated[ str , Meta( description="Your key's last four characters." ) ]
    using: Annotated[ Literal[ "yours" , "shared" , "none" ] , Meta( description="Whose key your searches use." ) ]
    policy: Policy


class ProviderKeysReply( Reply ):
    providers: list[ ProviderKey ]


def _mine( request: Request ) -> ProviderKeysReply:
    access = access_for( request )
    own = provider_keys.user_keys( get_store( request ) , actor_from( request ).user.id )
    return ProviderKeysReply( providers=[ ProviderKey(
        id=name , name=PROVIDERS[ name ].name , allowance=PROVIDERS[ name ].allowance , site=PROVIDERS[ name ].site ,
        key_set=name in own , key_hint=provider_keys.hint( own[ name ] ) if name in own else "" ,
        using=access.origin.get( name , "none" ) , policy=access.policy[ name ] ,  # type: ignore[arg-type]
    ) for name in provider_keys.KEYED ] )


@route(
    "GET /api/account/provider-keys" , summary="Your search provider keys" , tag="Account" , access=SESSION_ONLY ,
    description="For each provider that needs a key: whether you have your own (never the key itself), and whose your searches use." ,
)
def list_provider_keys( request: Request , body: NoInput ) -> ProviderKeysReply:
    return _mine( request )


class SetProviderKey( RequestType ):
    provider: KeyedProvider
    key: Annotated[ str , Meta( min_length=8 , max_length=provider_keys.MAX_KEY_LENGTH , pattern=r"^[\x21-\x7e]+$" ,
                                extra={ "error": "paste the key: 8 to 400 characters, no spaces" } ) ]


class OneProvider( RequestType ):
    provider: KeyedProvider


@route(
    "POST /api/account/provider-keys/{provider}" , summary="Set your key for a provider" , tag="Account" , access=SESSION_ONLY ,
    description="Saves your own key, sealed on your account. Your searches use it instead of any shared one." ,
)
def set_provider_key( request: Request , body: SetProviderKey ) -> ProviderKeysReply:
    if not provider_keys.set_user_key( get_store( request ) , actor_from( request ).user.id , body.provider , body.key ):
        raise Refused.internal( "provider keys: the signed-in account has no record" )
    return _mine( request )


@route(
    "POST /api/account/provider-keys/{provider}/delete" , summary="Remove your key for a provider" , tag="Account" , access=SESSION_ONLY , errors=( 404 , ) ,
    description="Forgets your key. Your searches use the shared one, where the owner allows it." ,
)
def delete_provider_key( request: Request , body: OneProvider ) -> ProviderKeysReply:
    if not provider_keys.delete_user_key( get_store( request ) , actor_from( request ).user.id , body.provider ):
        raise Refused( 404 , "You have no key for that provider." )
    return _mine( request )


# --- the owner's shared keys --------------------------------------------------


class SharedKey( Reply ):
    api_name: ClassVar[ str ] = "SharedKey"
    id: str
    name: str
    allowance: str
    site: str
    key_set: bool
    key_hint: str
    policy: Policy


class SharedKeysReply( Reply ):
    providers: list[ SharedKey ]


def _shared( request: Request ) -> SharedKeysReply:
    shared = provider_keys.shared_keys( get_config( request ).file )
    policy = provider_keys.get_policy( control_store( request ) )
    return SharedKeysReply( providers=[ SharedKey(
        id=name , name=PROVIDERS[ name ].name , allowance=PROVIDERS[ name ].allowance , site=PROVIDERS[ name ].site ,
        key_set=name in shared , key_hint=provider_keys.hint( shared[ name ] ) if name in shared else "" , policy=policy[ name ] ,  # type: ignore[arg-type]
    ) for name in provider_keys.KEYED ] )


def _save( request: Request , name: str , key: str ) -> None:
    try:
        get_settings( request ).set_secret_values( { f"provider_keys.{name}": key } )
    except ConfigError as error:
        raise Refused( 409 , f"config.yaml could not be changed: {error}" ) from None


@route(
    "GET /api/owner/provider-keys" , summary="Shared search provider keys" , tag="Owner" , role=OWNER ,
    description="Which providers have a key everyone shares (never the key itself), and who may use it." ,
)
def list_shared_keys( request: Request , body: NoInput ) -> SharedKeysReply:
    return _shared( request )


@route(
    "POST /api/owner/provider-keys/{provider}" , summary="Set a shared provider key" , tag="Owner" , role=OWNER , errors=( 409 , ) ,
    description="Saves the key in config.yaml (provider_keys), replacing the provider's shared key." ,
)
def set_shared_key( request: Request , body: SetProviderKey ) -> SharedKeysReply:
    _save( request , body.provider , body.key )
    audit( request , KIND_ADMIN , "shared provider key set" , { "provider": body.provider } )
    return _shared( request )


@route(
    "POST /api/owner/provider-keys/{provider}/delete" , summary="Remove a shared provider key" , tag="Owner" , role=OWNER , errors=( 404 , 409 ) ,
    description="Removes the key from config.yaml. People without their own key can no longer use the provider." ,
)
def delete_shared_key( request: Request , body: OneProvider ) -> SharedKeysReply:
    if body.provider not in provider_keys.shared_keys( get_config( request ).file ):
        raise Refused( 404 , "That provider has no shared key." )
    _save( request , body.provider , "" )
    audit( request , KIND_ADMIN , "shared provider key removed" , { "provider": body.provider } )
    return _shared( request )


class SetKeyPolicy( RequestType ):
    provider: KeyedProvider
    policy: Policy


@route(
    "POST /api/owner/provider-keys/{provider}/policy" , summary="Who may use a shared provider key" , tag="Owner" , role=OWNER ,
    description="shared lets people without their own key use the owner's; own makes everyone but the owner bring one." ,
)
def set_key_policy( request: Request , body: SetKeyPolicy ) -> SharedKeysReply:
    provider_keys.set_policy( control_store( request ) , body.provider , body.policy )
    audit( request , KIND_ADMIN , "provider key policy changed" , { "provider": body.provider , "policy": body.policy } )
    return _shared( request )
