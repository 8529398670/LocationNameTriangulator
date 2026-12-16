"""The search providers, by id: what each is, what it needs, and its search."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from app.places import google , mapbox , osm , overture , serpapi , tomtom
from app.places.base import Area , Ask , Found

DOWNLOADED = "downloaded"
OSM = "osm"


@dataclass( frozen=True )
class Provider:
    id: str
    name: str
    needs_key: bool
    # What one key costs or allows, shown beside it.
    allowance: str
    # Where to get a key, or read about it.
    site: str
    # The credit its terms ask to be shown with its results.
    credit: str
    search: Callable[ [ str , Area , Ask ] , Found ]


PROVIDERS: dict[ str , Provider ] = { provider.id: provider for provider in (
    Provider( "google" , "Google Maps" , True , "Up to 60 places per landmark. Each 20 is one billed request." ,
              "https://console.cloud.google.com/google/maps-apis/credentials" , "Google Maps" , google.search ) ,
    Provider( "tomtom" , "TomTom" , True , "Up to 100 places per landmark, one request each." ,
              "https://developer.tomtom.com/user/me/apps" , "© TomTom" , tomtom.search ) ,
    Provider( "mapbox" , "Mapbox" , True , "Up to 40 places per landmark, four requests each." ,
              "https://console.mapbox.com/account/access-tokens/" , "© Mapbox © OpenStreetMap" , mapbox.search ) ,
    Provider( "serpapi" , "SerpApi (Google Maps)" , True , "Up to 20 places per landmark. Each landmark spends one search of the plan." ,
              "https://serpapi.com/manage-api-key" , "Google Maps, by SerpApi" , serpapi.search ) ,
    Provider( OSM , "OpenStreetMap" , False , "Up to 200 places per landmark. Free, and sometimes busy." ,
              "https://www.openstreetmap.org/copyright" , "© OpenStreetMap contributors" , osm.search ) ,
    Provider( DOWNLOADED , "Downloaded places" , False , "Searched on this server. Only in areas the owner has downloaded." ,
              "https://docs.overturemaps.org/guides/places/" , "Overture Maps Foundation" , overture.search ) ,
) }

KEYED = tuple( provider.id for provider in PROVIDERS.values() if provider.needs_key )
