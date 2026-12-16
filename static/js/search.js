// The Search screen: an area, the landmarks someone can see, and the spots
// where those landmarks are close together (POST /api/places/search).
//
// The bars are the only state, and they live in the page: a deleted bar is
// kept by its undo step, so it comes back with what was typed in it. The
// provider, the distance and the units (a card on the Account screen) are saved
// on the account. Distances are meters everywhere but on the screen.
const Search = {
  defaultBars: 3,
  options: null,
  // The last results, to write again when the units change.
  reply: null,
  // Whether this account may save its choices: a viewer may search only.
  canSave: false,
  // What a custom distance can be typed in: the language.yaml name and the
  // meters in one.
  customUnits: {
    metric: [ [ "meters" , 1 ] , [ "kilometers" , 1000 ] ],
    standard: [ [ "feet" , 0.3048 ] , [ "miles" , 1609.344 ] ],
  },

  async init( me ) {
    // Someone looking through a view link may not spend the account's searches.
    if ( me.viewing ) return;
    this.canSave = me.role !== "viewer";
    Dom.show( Dom.get( "search-panel" ) , true );
    Nav.fallback = "search";
    for ( let count = 0; count < this.defaultBars; count += 1 ) this.bars().appendChild( this.bar() );
    this.number();
    Dom.onPress( Dom.get( "search-add" ) , () => this.add() );
    Dom.onPress( Dom.get( "search-near" ) , () => this.near() );
    Dom.onSubmit( Dom.get( "search-form" ) , ( event ) => this.run( event ) );
    Dom.get( "search-provider" ).addEventListener( "change" , () => this.choose() );
    Dom.get( "search-distance" ).addEventListener( "change" , () => this.chooseDistance() );
    Dom.get( "search-custom-value" ).addEventListener( "change" , () => this.chooseCustom() );
    Dom.get( "search-custom-unit" ).addEventListener( "change" , () => this.chooseCustom() );
    Dom.get( "units" ).addEventListener( "change" , () => this.chooseUnits() );
    await this.load();
  },

  // A language.yaml string with its {name} placeholders filled in.
  fill( key , values ) {
    return Object.keys( values ).reduce( ( text , name ) => text.replace( "{" + name + "}" , () => String( values[ name ] ) ) , I18n.get( key ) );
  },

  // Meters, as text in this person's units.
  distance( meters ) {
    const write = ( key , count , digits ) => this.fill( key , { count: count.toLocaleString( undefined , { maximumFractionDigits: digits } ) } );
    if ( this.options && this.options.units === "standard" ) {
      return meters >= 400 ? write( "search.miles" , meters / 1609.344 , 2 ) : write( "search.feet" , meters / 0.3048 , 0 );
    }
    return meters >= 1000 ? write( "search.kilometers" , meters / 1000 , 1 ) : write( "search.meters" , meters , 0 );
  },

  // A distance that was chosen, as text.
  limit( meters ) {
    const { count , unit } = this.written( meters );
    return this.fill( "search." + unit , { count: count.toLocaleString( undefined , { maximumFractionDigits: 3 } ) } );
  },

  // A chosen distance as the number and unit it stands for. It is kept as a
  // whole number of meters, so its feet are up to two off: the roundest number
  // of feet that makes the same meters is the one that was meant.
  written( meters ) {
    if ( this.options.units !== "standard" ) return meters >= 1000 ? { count: meters / 1000 , unit: "kilometers" } : { count: meters , unit: "meters" };
    if ( meters >= 400 ) return { count: Math.round( meters / 16.09344 ) / 100 , unit: "miles" };
    const rounded = [ 100 , 50 , 10 , 5 , 1 ].map( ( step ) => Math.round( meters / 0.3048 / step ) * step );
    return { count: rounded.find( ( feet ) => Math.round( feet * 0.3048 ) === meters ) , unit: "feet" };
  },

  // --- the bars ---------------------------------------------------------------

  bars() {
    return Dom.get( "search-bars" );
  },

  bar() {
    const row = Dom.el( "div" , { class: "input-group" , children: [
      Dom.el( "input" , { class: "form-control" , attrs: { type: "text" , maxlength: "100" , autocomplete: "off" , enterkeyhint: "search" } } ),
      Dom.el( "button" , {
        class: "btn btn-outline-secondary",
        attrs: { type: "button" },
        children: [ Dom.el( "i" , { class: "bi bi-x-lg" , attrs: { "aria-hidden": "true" } } ) ],
        on: { click: () => this.remove( row ) },
      } ),
    ] } );
    return row;
  },

  // Names each bar by its place in the list, and stops at one bar and at the most.
  number() {
    const rows = Array.from( this.bars().children );
    rows.forEach( ( row , index ) => {
      const input = row.querySelector( "input" );
      const button = row.querySelector( "button" );
      const label = this.fill( "search.delete_label" , { number: index + 1 } );
      input.setAttribute( "aria-label" , this.fill( "search.landmark_label" , { number: index + 1 } ) );
      input.placeholder = I18n.get( "search.landmark_example_" + ( index + 1 ) ) || I18n.get( "search.landmark_placeholder" );
      button.setAttribute( "aria-label" , label );
      button.title = label;
      button.disabled = rows.length === 1;
    } );
    Dom.get( "search-add" ).disabled = rows.length >= ( this.options ? this.options.max_landmarks : 8 );
  },

  put( row , index ) {
    this.bars().insertBefore( row , this.bars().children[ index ] || null );
    this.number();
  },

  take( row ) {
    row.remove();
    this.number();
  },

  async add() {
    const row = this.bar();
    const index = this.bars().children.length;
    await Undo.run( { label: I18n.get( "undo.landmark_added" ) , do: () => this.put( row , index ) , undo: () => this.take( row ) } );
    row.querySelector( "input" ).focus( { preventScroll: true } );
  },

  async remove( row ) {
    const index = Array.from( this.bars().children ).indexOf( row );
    await Undo.run( { label: I18n.get( "undo.landmark_deleted" ) , toast: true , do: () => this.take( row ) , undo: () => this.put( row , index ) } );
  },

  // --- the provider and the distance --------------------------------------------

  async load() {
    this.render( await Api.request( "/api/places/options" ) );
  },

  render( options ) {
    this.options = options;
    Dom.swap( Dom.get( "search-provider" ) , ...options.providers.map( ( provider ) => {
      const option = Dom.el( "option" , { text: provider.usable ? provider.name : this.fill( "search.provider_needs_key" , { provider: provider.name } ) , attrs: { value: provider.id } } );
      option.disabled = !provider.usable;
      return option;
    } ) );
    Dom.show( Dom.get( "units-card" ) , true );
    this.showUnits();
    this.number();
  },

  // The units, and the distances offered in them.
  showUnits() {
    Dom.get( "units" ).value = this.options.units;
    Dom.swap( Dom.get( "search-distance" ) ,
      ...this.offered().map( ( meters ) => Dom.el( "option" , { text: this.limit( meters ) , attrs: { value: meters } } ) ) ,
      Dom.el( "option" , { text: I18n.get( "search.distance_custom" ) , attrs: { value: "custom" } } ) );
    Dom.swap( Dom.get( "search-custom-unit" ) , ...this.customUnits[ this.options.units ].map( ( [ name ] ) => Dom.el( "option" , { text: I18n.get( "search.unit_" + name ) , attrs: { value: name } } ) ) );
    // Whatever was typed was in the other units.
    Dom.get( "search-custom-value" ).value = "";
    this.show( this.options );
  },

  offered() {
    return this.options.distances[ this.options.units ];
  },

  // Whether meters is none of the offered distances, in either units.
  isCustom( meters ) {
    return !Object.values( this.options.distances ).some( ( offered ) => offered.includes( meters ) );
  },

  // The offered distance closest to meters: the saved one may have been picked
  // in the other units.
  nearest( meters ) {
    return this.offered().reduce( ( best , each ) => Math.abs( each - meters ) < Math.abs( best - meters ) ? each : best );
  },

  show( chosen ) {
    Dom.get( "search-provider" ).value = chosen.provider;
    this.showDistance( chosen.distance );
    const provider = this.options.providers.find( ( each ) => each.id === chosen.provider );
    Dom.text( Dom.get( "search-allowance" ) , provider ? provider.allowance : "" );
  },

  showDistance( meters ) {
    // What is typed there already says it: leave it as it was typed, even if
    // it is also one of the offered ones.
    if ( Dom.get( "search-distance" ).value === "custom" && this.customMeters() === meters ) return;
    const custom = this.isCustom( meters );
    Dom.get( "search-distance" ).value = custom ? "custom" : String( this.nearest( meters ) );
    Dom.show( Dom.get( "search-custom" ) , custom );
    Dom.clearFieldError( Dom.get( "search-custom-value" ) );
    if ( custom ) this.fillCustom( meters );
  },

  fillCustom( meters ) {
    const { count , unit } = this.written( meters );
    Dom.get( "search-custom-value" ).value = String( count );
    Dom.get( "search-custom-unit" ).value = unit;
  },

  // The typed distance in whole meters, or null when it is not one that can be
  // searched with.
  customMeters() {
    const unit = this.customUnits[ this.options.units ].find( ( [ name ] ) => name === Dom.get( "search-custom-unit" ).value );
    const meters = Math.round( Number( Dom.get( "search-custom-value" ).value ) * unit[ 1 ] );
    return meters >= this.options.min_distance && meters <= this.options.max_distance ? meters : null;
  },

  customProblem() {
    Dom.fieldError( Dom.get( "search-custom-value" ) , this.fill( "search.custom_invalid" , { min: this.limit( this.options.min_distance ) , max: this.limit( this.options.max_distance ) } ) );
  },

  // Picking "Custom..." opens the box with the distance there was; nothing
  // changes until another is typed.
  chooseDistance() {
    const custom = Dom.get( "search-distance" ).value === "custom";
    Dom.show( Dom.get( "search-custom" ) , custom );
    Dom.clearFieldError( Dom.get( "search-custom-value" ) );
    if ( !custom ) return this.choose();
    this.fillCustom( this.options.distance );
    Dom.get( "search-custom-value" ).focus( { preventScroll: true } );
    Dom.get( "search-custom-value" ).select();
  },

  chooseCustom() {
    const meters = this.customMeters();
    if ( meters === null ) return this.customProblem();
    Dom.clearFieldError( Dom.get( "search-custom-value" ) );
    if ( meters !== this.options.distance ) return this.choose();
  },

  // The distance on the screen: undefined until the choices have loaded, null
  // when what is typed cannot be searched with.
  pickedDistance() {
    const value = Dom.get( "search-distance" ).value;
    return value === "custom" ? this.customMeters() : Number( value ) || undefined;
  },

  async choose() {
    const before = { provider: this.options.provider , distance: this.options.distance };
    const after = { provider: Dom.get( "search-provider" ).value , distance: this.pickedDistance() || this.options.distance };
    const save = async ( chosen ) => {
      if ( this.canSave ) await Api.post( "/api/account/place-search" , chosen );
      Object.assign( this.options , chosen );
      this.show( chosen );
    };
    try {
      await Undo.run( { label: I18n.get( "undo.search_choice" ) , do: () => save( after ) , undo: () => save( before ) } );
    } catch ( error ) {
      this.show( before );
      App.showError( error.message );
    }
  },

  async chooseUnits() {
    const before = this.options.units;
    const after = Dom.get( "units" ).value;
    const save = async ( units ) => {
      if ( this.canSave ) await Api.post( "/api/account/units" , { units: units } );
      this.options.units = units;
      this.showUnits();
      if ( this.reply ) this.write( this.reply );
    };
    try {
      await Undo.run( { label: I18n.get( "undo.units" ) , do: () => save( after ) , undo: () => save( before ) } );
    } catch ( error ) {
      this.showUnits();
      App.showError( error.message );
    }
  },

  // --- where --------------------------------------------------------------------

  // Puts this device's position in the area box, where it can be seen and changed.
  async near() {
    if ( !window.isSecureContext || !navigator.geolocation ) {
      Dom.toast( I18n.get( "search.near_needs_https" ) , "error" );
      return;
    }
    try {
      const found = await new Promise( ( resolve , reject ) => {
        navigator.geolocation.getCurrentPosition( resolve , reject , { enableHighAccuracy: true , timeout: 15000 , maximumAge: 60000 } );
      } );
      const input = Dom.get( "search-area" );
      Dom.clearFieldError( input );
      input.value = this.coords( found.coords.latitude , found.coords.longitude );
    } catch ( error ) {
      Dom.toast( I18n.get( error.code === 1 ? "search.near_refused" : "search.near_failed" ) , "error" );
    }
  },

  // --- searching ------------------------------------------------------------------

  async run( event ) {
    event.preventDefault();
    const area = Dom.get( "search-area" );
    const inputs = Array.from( this.bars().querySelectorAll( "input" ) );
    const landmarks = inputs.map( ( input ) => input.value.trim() ).filter( Boolean );
    if ( area.value.trim() === "" ) {
      Dom.fieldError( area , I18n.get( "search.area_missing" ) );
      area.focus();
      return;
    }
    if ( landmarks.length === 0 ) {
      Dom.toast( I18n.get( "search.landmark_missing" ) , "error" );
      inputs[ 0 ].focus();
      return;
    }
    const distance = this.pickedDistance();
    if ( distance === null ) {
      this.customProblem();
      Dom.get( "search-custom-value" ).focus();
      return;
    }
    try {
      const reply = await Api.post( "/api/places/search" , {
        area: area.value.trim() , landmarks: landmarks ,
        // Left out until the choices have loaded: the server then uses the saved ones.
        provider: Dom.get( "search-provider" ).value || undefined , distance: distance ,
      } );
      this.results( reply );
    } catch ( error ) {
      if ( error.status === 404 ) Dom.fieldError( area , error.message );
      else this.failed( error.message );
    }
  },

  failed( message ) {
    this.reply = null;
    Dom.swap( Dom.get( "search-results" ) , Dom.el( "div" , { class: "alert alert-danger mb-0" , attrs: { role: "alert" } , text: message } ) );
    Dom.show( Dom.get( "search-results-card" ) , true );
    Dom.reveal( Dom.get( "search-results-card" ) );
  },

  results( reply ) {
    this.reply = reply;
    this.write( reply );
    Dom.show( Dom.get( "search-results-card" ) , true );
    Dom.reveal( Dom.get( "search-results-card" ) , "start" );
  },

  write( reply ) {
    const parts = [
      Dom.el( "p" , { class: "mb-1" , text: this.fill( "search.area_line" , { area: reply.area } ) } ),
      Dom.el( "p" , { class: "small text-body-secondary" , text: reply.landmarks.map( ( one ) => this.fill( "search.found" , { count: one.found , landmark: one.text } ) ).join( " · " ) } ),
    ];
    const limited = reply.landmarks.filter( ( one ) => one.limited ).map( ( one ) => one.text );
    if ( limited.length ) {
      parts.push( Dom.el( "div" , { class: "alert alert-warning" , text: this.fill( "search.limited" , { provider: reply.provider_name , landmarks: limited.join( ", " ) } ) } ) );
    }
    if ( reply.spots.length === 0 ) parts.push( Dom.el( "p" , { text: this.nothing( reply ) } ) );
    else parts.push( Dom.el( "ol" , { class: "list-unstyled row row-cols-1 row-cols-xl-2 g-3 mb-0" , children: reply.spots.map( ( spot , index ) => this.spot( spot , index , reply ) ) } ) );
    parts.push( Dom.el( "p" , { class: "small text-body-secondary mt-3 mb-0" , text: this.fill( "search.credit" , { credit: reply.credit } ) } ) );
    Dom.swap( Dom.get( "search-results" ) , ...parts );
  },

  nothing( reply ) {
    const there = reply.landmarks.filter( ( one ) => one.found > 0 ).length;
    if ( there === 0 ) return I18n.get( "search.none_found" );
    if ( there === 1 ) return I18n.get( "search.one_found" );
    return this.fill( "search.none_close" , { distance: this.limit( reply.distance ) } );
  },

  // One result: its map, then what is there.
  spot( spot , index , reply ) {
    const total = reply.landmarks.length;
    const names = spot.places.map( ( place ) => place.name ).join( " + " );
    const body = [];
    if ( total === 1 ) {
      body.push( this.place( spot.places[ 0 ] , ( index + 1 ) + ". " ) );
    } else {
      const key = spot.missing.length === 0 ? "search.match_all" : "search.match_some";
      const title = this.fill( key , { found: spot.places.length , total: total , distance: this.distance( spot.spread ) } );
      body.push( Dom.el( "h4" , { class: "h6 mb-2" , text: ( index + 1 ) + ". " + title } ) , this.point( spot , names , this.pointLinks( spot , names ) ) );
      if ( spot.missing.length ) {
        const missing = spot.missing.map( ( each ) => reply.landmarks[ each ].text ).join( ", " );
        body.push( Dom.el( "p" , { class: "small text-body-secondary mt-2 mb-0" , text: this.fill( "search.missing" , { landmarks: missing } ) } ) );
      }
      body.push( Dom.el( "ul" , { class: "list-unstyled d-grid gap-3 border-top mt-3 mb-0 pt-3" , children: spot.places.map( ( place , at ) => Dom.el( "li" , { class: "d-flex gap-2" , children: [
        Dom.el( "span" , { class: "spot-letter" , text: SpotMap.letter( at ) } ),
        this.place( place , "" ),
      ] } ) ) } ) );
    }
    return Dom.el( "li" , { class: "col" , children: [ Dom.el( "div" , { class: "card h-100 overflow-hidden" , children: [
      SpotMap.make( spot.places , this.fill( "search.map_label" , { name: names } ) ),
      Dom.el( "div" , { class: "card-body" , children: body } ),
    ] } ) ] } );
  },

  place( place , before ) {
    const children = [ Dom.el( "div" , { class: "fw-semibold" , text: before + place.name } ) ];
    if ( place.address ) children.push( Dom.el( "div" , { class: "small text-body-secondary" , text: place.address } ) );
    children.push( this.point( place , place.name , this.placeLinks( place ) ) );
    return Dom.el( "div" , { children: children } );
  },

  coords( lat , lon ) {
    return lat.toFixed( 6 ) + ", " + lon.toFixed( 6 );
  },

  // Map addresses for a bare point, such as the middle of a spot.
  pointLinks( at , name ) {
    const both = at.lat.toFixed( 6 ) + "," + at.lon.toFixed( 6 );
    return {
      google: "https://www.google.com/maps/search/?" + new URLSearchParams( { api: "1" , query: both } ),
      apple: "https://maps.apple.com/place?" + new URLSearchParams( { coordinate: both , name: name } ),
    };
  },

  // Map addresses that open the place itself: Google by its place id, else by
  // name and street address; Apple, whose ids no provider gives, by name and
  // street address. With neither, the point.
  placeLinks( place ) {
    const links = this.pointLinks( place , place.name );
    // A number before the first comma: "1542 Wayne Ave, Dayton", not just "Dayton".
    const street = /\d/.test( place.address.split( "," )[ 0 ] );
    const query = place.address ? place.name + ", " + place.address : place.name;
    if ( place.google_place_id ) {
      links.google = "https://www.google.com/maps/search/?" + new URLSearchParams( { api: "1" , query: query , query_place_id: place.google_place_id } );
    } else if ( street && place.name ) {
      links.google = "https://www.google.com/maps/search/?" + new URLSearchParams( { api: "1" , query: query } );
    }
    if ( street ) links.apple += "&" + new URLSearchParams( { address: place.address } );
    return links;
  },

  // The coordinates with their copy button, and the two map links.
  point( at , name , links ) {
    const coords = Dom.el( "code" , { class: "user-select-all" , text: this.coords( at.lat , at.lon ) } );
    return Dom.el( "div" , { class: "d-flex flex-wrap align-items-center gap-2 mt-1" , children: [
      coords,
      Dom.el( "button" , {
        class: "btn btn-sm btn-outline-secondary",
        attrs: { type: "button" , "aria-label": this.fill( "search.copy_label" , { name: name } ) },
        children: [ Dom.el( "i" , { class: "bi bi-copy" , attrs: { "aria-hidden": "true" } } ) , Dom.el( "span" , { class: "ms-1" , text: I18n.get( "ui.copy" ) } ) ],
        on: { click: () => Dom.copy( coords ) },
      } ),
      this.mapLink( "search.google_maps" , links.google , name ),
      this.mapLink( "search.apple_maps" , links.apple , name ),
    ] } );
  },

  mapLink( key , href , name ) {
    return Dom.el( "a" , {
      class: "btn btn-sm btn-outline-primary",
      text: I18n.get( key ),
      attrs: { href: href , target: "_blank" , rel: "noopener noreferrer" , "aria-label": I18n.get( key ) + ": " + name },
    } );
  },
};
