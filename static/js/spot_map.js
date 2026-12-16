// A still map of a search result: OpenStreetMap tiles with a pin for each
// place, zoomed to show them all. The tile server's terms ask for the credit
// and for a Referer, which the page's own policy would leave out.
const SpotMap = {
  tile: 256,
  maxZoom: 17,
  // Room kept around the outermost pins, in pixels.
  margin: 36,

  // The name a place has on the map and in the list beside it: A, B, C.
  letter( index ) {
    return String.fromCharCode( 65 + index );
  },

  // Where a point is on the whole world's map at zoom, in pixels (Web Mercator).
  pixel( at , zoom ) {
    const size = this.tile * 2 ** zoom;
    const sine = Math.sin( Math.max( -85.0511 , Math.min( 85.0511 , at.lat ) ) * Math.PI / 180 );
    return { x: ( at.lon + 180 ) / 360 * size , y: ( 0.5 - Math.log( ( 1 + sine ) / ( 1 - sine ) ) / ( 4 * Math.PI ) ) * size };
  },

  make( places , label ) {
    const picture = Dom.el( "div" , { attrs: { role: "img" , "aria-label": label } } );
    const map = Dom.el( "div" , { class: "spot-map" , children: [
      picture,
      Dom.el( "a" , { class: "spot-map-credit" , text: I18n.get( "search.map_credit" ) , attrs: { href: "https://www.openstreetmap.org/copyright" , target: "_blank" , rel: "noopener noreferrer" } } ),
    ] } );
    // Drawn once it has a size, and again when that changes.
    let drawn = "";
    new ResizeObserver( () => {
      const size = map.clientWidth + "x" + map.clientHeight;
      if ( size === drawn || !map.clientWidth ) return;
      drawn = size;
      this.draw( picture , places , map.clientWidth , map.clientHeight );
    } ).observe( map );
    return map;
  },

  draw( picture , places , width , height ) {
    let zoom = this.maxZoom;
    let points , left , right , top , bottom;
    for ( ; ; zoom -= 1 ) {
      points = places.map( ( place ) => this.pixel( place , zoom ) );
      const across = points.map( ( point ) => point.x );
      const down = points.map( ( point ) => point.y );
      [ left , right , top , bottom ] = [ Math.min( ...across ) , Math.max( ...across ) , Math.min( ...down ) , Math.max( ...down ) ];
      if ( zoom === 0 || ( right - left <= width - 2 * this.margin && bottom - top <= height - 2 * this.margin ) ) break;
    }
    const from = { x: Math.round( ( left + right - width ) / 2 ) , y: Math.round( ( top + bottom - height ) / 2 ) };
    const children = [];
    const count = 2 ** zoom;
    for ( let row = Math.floor( from.y / this.tile ); row * this.tile < from.y + height; row += 1 ) {
      if ( row < 0 || row >= count ) continue;
      for ( let column = Math.floor( from.x / this.tile ); column * this.tile < from.x + width; column += 1 ) {
        const tile = Dom.el( "img" , { class: "spot-map-tile" , attrs: {
          alt: "" , loading: "lazy" , draggable: "false" , crossorigin: "anonymous" , referrerpolicy: "strict-origin-when-cross-origin",
        } } );
        this.put( tile , column * this.tile - from.x , row * this.tile - from.y );
        // Set last: the attributes above decide how it is fetched.
        tile.src = "https://tile.openstreetmap.org/" + zoom + "/" + ( ( column % count + count ) % count ) + "/" + row + ".png";
        children.push( tile );
      }
    }
    // The first place's pin goes on top where two overlap.
    points.map( ( point , index ) => {
      const pin = Dom.el( "span" , { class: "spot-letter" , text: places.length > 1 ? this.letter( index ) : "" } );
      this.put( pin , point.x - from.x , point.y - from.y );
      return pin;
    } ).reverse().forEach( ( pin ) => children.push( pin ) );
    Dom.swap( picture , ...children );
  },

  // Through .style, which the page's policy allows; a style attribute it does not.
  put( node , x , y ) {
    node.style.left = x + "px";
    node.style.top = y + "px";
  },
};
