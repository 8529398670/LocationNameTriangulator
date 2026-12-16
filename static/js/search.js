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
    Dom.get( "search-distance" ).addEventListener( "change" , () => this.choose() );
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

  // A distance that was offered. It is a whole number of meters, so its feet
  // are a foot or two off the round number it stands for.
  limit( meters ) {
    if ( this.options.units !== "standard" || meters >= 400 ) return this.distance( meters );
    return this.distance( Math.round( meters / 3.048 ) * 3.048 );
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
    Dom.swap( Dom.get( "search-distance" ) , ...this.offered().map( ( meters ) => Dom.el( "option" , { text: this.limit( meters ) , attrs: { value: meters } } ) ) );
    this.show( this.options );
  },

  offered() {
    return this.options.distances[ this.options.units ];
  },

  // The offered distance closest to meters: the saved one may have been picked
  // in the other units.
  nearest( meters ) {
    return this.offered().reduce( ( best , each ) => Math.abs( each - meters ) < Math.abs( best - meters ) ? each : best );
  },

  show( chosen ) {
    Dom.get( "search-provider" ).value = chosen.provider;
    Dom.get( "search-distance" ).value = String( this.nearest( chosen.distance ) );
    const provider = this.options.providers.find( ( each ) => each.id === chosen.provider );
    Dom.text( Dom.get( "search-allowance" ) , provider ? provider.allowance : "" );
  },

  async choose() {
    const before = { provider: this.options.provider , distance: this.options.distance };
    const after = { provider: Dom.get( "search-provider" ).value , distance: Number( Dom.get( "search-distance" ).value ) };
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
    try {
      const reply = await Api.post( "/api/places/search" , {
        area: area.value.trim() , landmarks: landmarks ,
        // Left out until the choices have loaded: the server then uses the saved ones.
        provider: Dom.get( "search-provider" ).value || undefined , distance: Number( Dom.get( "search-distance" ).value ) || undefined ,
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
    else parts.push( Dom.el( "ol" , { class: "list-group list-group-flush" , children: reply.spots.map( ( spot , index ) => this.spot( spot , index , reply ) ) } ) );
    parts.push( Dom.el( "p" , { class: "small text-body-secondary mt-3 mb-0" , text: this.fill( "search.credit" , { credit: reply.credit } ) } ) );
    Dom.swap( Dom.get( "search-results" ) , ...parts );
  },

  nothing( reply ) {
    const there = reply.landmarks.filter( ( one ) => one.found > 0 ).length;
    if ( there === 0 ) return I18n.get( "search.none_found" );
    if ( there === 1 ) return I18n.get( "search.one_found" );
    return this.fill( "search.none_close" , { distance: this.limit( reply.distance ) } );
  },

  spot( spot , index , reply ) {
    const total = reply.landmarks.length;
    if ( total === 1 ) return Dom.el( "li" , { class: "list-group-item bg-transparent px-0 py-3" , children: [ this.place( spot.places[ 0 ] , index + 1 ) ] } );
    const key = spot.missing.length === 0 ? "search.match_all" : "search.match_some";
    const title = this.fill( key , { found: spot.places.length , total: total , distance: this.distance( spot.spread ) } );
    const children = [
      Dom.el( "h4" , { class: "h6 mb-2" , text: ( index + 1 ) + ". " + title } ),
      this.point( spot , spot.places.map( ( place ) => place.name ).join( " + " ) ),
    ];
    if ( spot.missing.length ) {
      const names = spot.missing.map( ( each ) => reply.landmarks[ each ].text ).join( ", " );
      children.push( Dom.el( "p" , { class: "small text-body-secondary mt-2 mb-0" , text: this.fill( "search.missing" , { landmarks: names } ) } ) );
    }
    children.push( Dom.el( "ul" , { class: "list-unstyled d-grid gap-3 mt-3 mb-0 ps-3 border-start" , children: spot.places.map( ( place ) => Dom.el( "li" , { children: [ this.place( place ) ] } ) ) } ) );
    return Dom.el( "li" , { class: "list-group-item bg-transparent px-0 py-3" , children: children } );
  },

  place( place , number ) {
    const children = [ Dom.el( "div" , { class: "fw-semibold" , text: ( number ? number + ". " : "" ) + place.name } ) ];
    if ( place.address ) children.push( Dom.el( "div" , { class: "small text-body-secondary" , text: place.address } ) );
    children.push( this.point( place , place.name ) );
    return Dom.el( "div" , { children: children } );
  },

  coords( lat , lon ) {
    return lat.toFixed( 6 ) + ", " + lon.toFixed( 6 );
  },

  // The coordinates with their copy button, and the two map links.
  point( at , name ) {
    const coords = Dom.el( "code" , { class: "user-select-all" , text: this.coords( at.lat , at.lon ) } );
    const both = at.lat.toFixed( 6 ) + "," + at.lon.toFixed( 6 );
    return Dom.el( "div" , { class: "d-flex flex-wrap align-items-center gap-2 mt-1" , children: [
      coords,
      Dom.el( "button" , {
        class: "btn btn-sm btn-outline-secondary",
        attrs: { type: "button" , "aria-label": this.fill( "search.copy_label" , { name: name } ) },
        children: [ Dom.el( "i" , { class: "bi bi-copy" , attrs: { "aria-hidden": "true" } } ) , Dom.el( "span" , { class: "ms-1" , text: I18n.get( "ui.copy" ) } ) ],
        on: { click: () => Dom.copy( coords ) },
      } ),
      this.mapLink( "search.google_maps" , "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent( both ) , name ),
      this.mapLink( "search.apple_maps" , "https://maps.apple.com/?ll=" + both + "&q=" + encodeURIComponent( name ) , name ),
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
