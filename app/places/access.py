"""Which keys a request's person may search with."""
from __future__ import annotations

from dataclasses import dataclass , field

from starlette.requests import Request

from app.core.db import Store
from app.core.security import actor_from , manager_from
from app.models import provider_keys
from app.models.users import get_owner_id
from app.places.base import Ask
from app.places.providers import PROVIDERS
from app.routes.helpers import get_config , get_store


@dataclass( frozen=True )
class Access:
    keys: dict[ str , str ] = field( repr=False )
    # Provider id -> "yours" or "shared".
    origin: dict[ str , str ]
    policy: dict[ str , str ]

    def usable( self , provider_id: str ) -> bool:
        return not PROVIDERS[ provider_id ].needs_key or provider_id in self.keys


def control_store( request: Request ) -> Store:
    """control.db: the key policy is the whole server's."""
    return manager_from( request ).control


def is_owner( request: Request ) -> bool:
    actor = actor_from( request )
    return actor is not None and actor.user.id == get_owner_id( get_store( request ) )


def access_for( request: Request ) -> Access:
    store = get_store( request )
    policy = provider_keys.get_policy( control_store( request ) )
    keys , origin = provider_keys.effective(
        provider_keys.shared_keys( get_config( request ).file ) ,
        provider_keys.user_keys( store , actor_from( request ).user.id ) , policy , is_owner( request ) ,
    )
    return Access( keys , origin , policy )


def ask_for( request: Request , key: str ) -> Ask:
    cfg = get_config( request )
    return Ask( key=key , timeout=float( cfg.file.places.timeout_seconds ) , overpass_urls=tuple( cfg.file.places.overpass_urls ) , app_dir=cfg.app_dir )
