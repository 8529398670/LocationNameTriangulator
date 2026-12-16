"""Where the things someone can see are close together. Pure geometry: no
network, no database.

Each landmark ("Walgreens") arrives with the places that matched it. A spot is
one place each for two or more landmarks, every pair of them within the chosen
distance. Spots matching more landmarks come first, then the tighter ones."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass

from app.places.base import METERS_PER_DEGREE , Place , distance , meters

MAX_SPOTS = 20
# Around one place, how many of each other landmark's places are tried, and
# how many combinations of them: bounds on the work in a crowded center.
NEAREST = 6
MAX_STEPS = 1500
# Two entries this close with the same name are one place listed twice.
SAME_NAME_M = 40
# Nearer still, one name inside the other is enough: "Walgreens" and
# "Walgreens Pharmacy" at one counter.
SAME_SPOT_M = 15
# Spots this close are near copies of each other, unless reach is smaller: a
# reach of miles would otherwise leave one spot for a whole town.
NEAR_COPY_M = 2000


@dataclass( frozen=True )
class Spot:
    # ( landmark's index , its place ), in landmark order.
    matches: tuple[ tuple[ int , Place ] , ... ]
    # The farthest apart any two of them are.
    spread: float

    @property
    def center( self ) -> tuple[ float , float ]:
        count = len( self.matches )
        return sum( p.lat for _ , p in self.matches ) / count , sum( p.lon for _ , p in self.matches ) / count


def _plain( name: str ) -> str:
    return re.sub( r"[\W_]+" , " " , re.sub( r"['’]" , "" , name.lower() ) ).strip()


def same_place( a: Place , b: Place ) -> bool:
    if a.id and a.id == b.id:
        return True
    apart = distance( a , b )
    if apart > SAME_NAME_M:
        return False
    one , two = _plain( a.name ) , _plain( b.name )
    return one == two or ( apart <= SAME_SPOT_M and bool( one ) and bool( two ) and ( one in two or two in one ) )


def only_named( text: str , places: list[ Place ] ) -> list[ Place ]:
    """Asked for a chain, some providers add its competitors: CVS among the
    Walgreens. When the best match is named after text and so are many of the
    rest, text is a name, and only the places carrying it are kept. A kind of
    place ("coffee shop") is left as it came."""
    wanted = _plain( text )
    named = [ place for place in places if wanted in _plain( place.name ) ]
    if wanted and places and _plain( places[ 0 ].name ).startswith( wanted ) and len( named ) >= 0.3 * len( places ):
        return named
    return places


class _Grid:
    """Places by map square, so finding what is near one is not a scan."""

    def __init__( self , places: list[ Place ] , reach: float ) -> None:
        self.reach = reach
        self.high = reach / METERS_PER_DEGREE
        # One width for every row, from the row where a degree is shortest.
        farthest = max( ( abs( p.lat ) for p in places ) , default=0.0 )
        self.wide = self.high / max( 0.02 , math.cos( math.radians( min( 89.0 , farthest ) ) ) )
        self.cells: dict[ tuple[ int , int ] , list[ Place ] ] = defaultdict( list )
        for place in places:
            self.cells[ self._cell( place ) ].append( place )

    def _cell( self , place: Place ) -> tuple[ int , int ]:
        return math.floor( place.lat / self.high ) , math.floor( place.lon / self.wide )

    def near( self , place: Place ) -> list[ Place ]:
        """Within reach of place, nearest first."""
        row , column = self._cell( place )
        found = []
        # Two columns each way: nearer the equator a square is wider than it
        # needs to be, but a place poleward of every one here has narrower ones.
        for r in range( row - 1 , row + 2 ):
            for c in range( column - 2 , column + 3 ):
                for other in self.cells.get( ( r , c ) , () ):
                    apart = distance( place , other )
                    if apart <= self.reach:
                        found.append( ( apart , other ) )
        found.sort( key=lambda item: item[ 0 ] )
        return [ other for _ , other in found ]


def unique( places: list[ Place ] ) -> list[ Place ]:
    """places without the ones listed twice, the first of each kept."""
    cells: dict[ tuple[ int , int ] , list[ Place ] ] = defaultdict( list )
    kept = []
    size = 0.001
    for place in places:
        row , column = math.floor( place.lat / size ) , math.floor( place.lon / size )
        around = ( other for r in range( row - 1 , row + 2 ) for c in range( column - 1 , column + 2 ) for other in cells.get( ( r , c ) , () ) )
        if any( same_place( place , other ) for other in around ):
            continue
        cells[ ( row , column ) ].append( place )
        kept.append( place )
    return kept


def _best( index: int , seed: Place , options: list[ tuple[ int , list[ Place ] ] ] , reach: float ) -> Spot | None:
    """The best spot around seed: most landmarks, then tightest."""
    best: tuple[ int , float , tuple[ tuple[ int , Place ] , ... ] ] = ( 1 , 0.0 , () )
    steps = 0

    def walk( at: int , chosen: list[ tuple[ int , Place ] ] , spread: float ) -> None:
        nonlocal best , steps
        steps += 1
        possible = len( chosen ) + len( options ) - at
        if steps > MAX_STEPS or possible < best[ 0 ] or ( possible == best[ 0 ] and spread >= best[ 1 ] ):
            return
        if at == len( options ):
            if len( chosen ) > best[ 0 ] or ( len( chosen ) == best[ 0 ] and spread < best[ 1 ] ):
                best = ( len( chosen ) , spread , tuple( chosen ) )
            return
        landmark , places = options[ at ]
        for place in places:
            farthest = spread
            for _ , other in chosen:
                farthest = max( farthest , distance( place , other ) )
            if farthest > reach or any( same_place( place , other ) for _ , other in chosen ):
                continue
            walk( at + 1 , [ *chosen , ( landmark , place ) ] , farthest )
        walk( at + 1 , chosen , spread )

    walk( 0 , [ ( index , seed ) ] , 0.0 )
    if best[ 0 ] < 2:
        return None
    return Spot( tuple( sorted( best[ 2 ] , key=lambda item: item[ 0 ] ) ) , best[ 1 ] )


def find_spots( landmarks: list[ list[ Place ] ] , reach: float , limit: int = MAX_SPOTS ) -> list[ Spot ]:
    grids = [ _Grid( places , reach ) for places in landmarks ]
    found: dict[ tuple , Spot ] = {}
    for index , places in enumerate( landmarks ):
        for seed in places:
            options = [ ( other , near[ :NEAREST ] ) for other , grid in enumerate( grids ) if other != index and ( near := grid.near( seed ) ) ]
            if not options:
                continue
            spot = _best( index , seed , options , reach )
            if spot is not None:
                found.setdefault( tuple( ( i , p.lat , p.lon , p.name ) for i , p in spot.matches ) , spot )
    kept: list[ Spot ] = []
    for spot in sorted( found.values() , key=lambda s: ( -len( s.matches ) , s.spread ) ):
        if len( kept ) >= limit:
            break
        wanted = { index for index , _ in spot.matches }
        lat , lon = spot.center
        # A near copy of a better spot: the same landmarks or fewer, close by.
        if any( wanted <= { index for index , _ in other.matches } and meters( lat , lon , *other.center ) <= min( reach , NEAR_COPY_M ) for other in kept ):
            continue
        kept.append( spot )
    return kept
