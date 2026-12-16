"""How a person searches (app/routes/places.py): their provider, distance and
units, each kept on their own account."""
from __future__ import annotations

import unittest
from unittest import mock

from app.models import place_search
from app.places import google , serpapi , triangulate
from app.places.base import METERS_PER_DEGREE , Area , Ask , Place
from app.tests.route_support import RoutesTestCase


class PlaceSearchTest( RoutesTestCase ):
    def auth( self , key: str ) -> dict[ str , str ]:
        return { "Authorization": f"Bearer {key}" }

    def test_units_are_saved_for_one_person( self ) -> None:
        place_search.save_units( self.store , self.user.id , "standard" )
        self.assertEqual( place_search.get_units( self.store , self.user.id ) , "standard" )
        self.assertEqual( place_search.get_units( self.store , self.admin.id ) , "metric" )

    def test_the_route_saves_units_and_leaves_the_distance( self ) -> None:
        headers = self.auth( self.user_key )
        self.assertEqual( self.client.get( "/api/places/options" , headers=headers ).json()[ "units" ] , "metric" )
        reply = self.client.post( "/api/account/units" , headers=headers , json={ "units": "standard" } )
        self.assertEqual( reply.status_code , 200 , reply.text )
        again = self.client.get( "/api/places/options" , headers=headers ).json()
        self.assertEqual( ( again[ "units" ] , again[ "distance" ] ) , ( "standard" , place_search.DEFAULT_DISTANCE ) )
        self.assertEqual( self.client.post( "/api/account/units" , headers=headers , json={ "units": "cubits" } ).status_code , 400 )

    def test_every_offered_distance_can_be_saved( self ) -> None:
        headers = self.auth( self.user_key )
        for offered in place_search.DISTANCES.values():
            for distance in offered:
                reply = self.client.post( "/api/account/place-search" , headers=headers , json={ "provider": "osm" , "distance": distance } )
                self.assertEqual( ( reply.status_code , reply.json().get( "distance" ) ) , ( 200 , distance ) )
        for distance in ( place_search.MIN_DISTANCE - 1 , place_search.MAX_DISTANCE + 1 ):
            reply = self.client.post( "/api/account/place-search" , headers=headers , json={ "provider": "osm" , "distance": distance } )
            self.assertEqual( reply.status_code , 400 )

    def test_a_custom_distance_can_be_saved( self ) -> None:
        headers = self.auth( self.user_key )
        options = self.client.get( "/api/places/options" , headers=headers ).json()
        for distance in ( options[ "min_distance" ] , 137 , options[ "max_distance" ] ):
            reply = self.client.post( "/api/account/place-search" , headers=headers , json={ "provider": "osm" , "distance": distance } )
            self.assertEqual( ( reply.status_code , reply.json().get( "distance" ) ) , ( 200 , distance ) )


class GooglePlaceIdTest( unittest.TestCase ):
    area = Area( 39.0 , -85.0 , 40.0 , -84.0 )

    def test_google_gives_its_place_id( self ) -> None:
        row = { "id": "ChIJabc" , "displayName": { "text": "Walgreens" } , "location": { "latitude": 39.7 , "longitude": -84.1 } }
        with mock.patch.object( google , "request_json" , return_value={ "places": [ row ] } ):
            self.assertEqual( google.search( "Walgreens" , self.area , Ask() ).places[ 0 ].google_place_id , "ChIJabc" )

    def test_serpapi_gives_only_a_real_place_id( self ) -> None:
        spot = { "latitude": 39.7 , "longitude": -84.1 }
        rows = [ { "title": "A" , "place_id": "ChIJabc" , "gps_coordinates": spot } , { "title": "B" , "data_id": "0x1:0x2" , "gps_coordinates": spot } ]
        with mock.patch.object( serpapi , "request_json" , return_value={ "local_results": rows } ):
            places = serpapi.search( "x" , self.area , Ask() ).places
        self.assertEqual( [ place.google_place_id for place in places ] , [ "ChIJabc" , "" ] )


class FarReachTest( unittest.TestCase ):
    def test_a_long_reach_keeps_spots_across_town( self ) -> None:
        def place( name: str , north: float ) -> Place:
            return Place( id="" , name=name , address="" , lat=north / METERS_PER_DEGREE , lon=0.0 )

        spots = triangulate.find_spots( [ [ place( "A" , 0 ) , place( "A" , 5000 ) ] , [ place( "B" , 100 ) , place( "B" , 5100 ) ] ] , 10000 )
        self.assertEqual( [ round( spot.spread ) for spot in spots ] , [ 100 , 100 ] )


if __name__ == "__main__":
    unittest.main()
