// "Downloaded areas" on the owner's Search data screen: places from Overture
// Maps kept on this server. A download runs on the server, one at a time, and
// the list follows it (the "place_areas" topic).
const PlaceAreas = {
  path: "/api/owner/place-areas",

  async init( me ) {
    if ( !me.is_owner ) return;
    Dom.onSubmit( Dom.get( "place-area-form" ) , ( event ) => this.add( event ) );
    Changes.watch( "place_areas" , { screen: "search-data" , refresh: () => this.refresh() } );
    await this.refresh();
  },

  async refresh() {
    this.render( await Api.request( this.path ) );
  },

  async add( event ) {
    event.preventDefault();
    const input = Dom.get( "place-area-name" );
    const area = input.value.trim();
    if ( area.length < 2 ) {
      Dom.fieldError( input , I18n.get( "place_areas.name_missing" ) );
      input.focus();
      return;
    }
    try {
      const size = await Api.post( this.path + "/estimate" , { area: area } );
      const megabytes = size.megabytes < 10 ? size.megabytes.toFixed( 1 ) : Math.round( size.megabytes ).toLocaleString();
      if ( !( await Dom.confirm( Search.fill( "place_areas.confirm" , { name: size.name , megabytes: megabytes } ) ) ) ) return;
      this.render( await Api.post( this.path , { area: area } ) );
      input.value = "";
    } catch ( error ) {
      Dom.fieldError( input , error.message );
    }
  },

  render( reply ) {
    const busy = reply.areas.some( ( area ) => area.downloading );
    Dom.swap( Dom.get( "place-areas-table" ).tBodies[ 0 ] , ...reply.areas.map( ( area ) => this.row( area , busy ) ) );
    Pager.label( "place-areas-table" );
    Dom.show( Dom.get( "place-areas-list" ) , reply.areas.length > 0 );
    Dom.show( Dom.get( "place-areas-empty" ) , reply.areas.length === 0 );
  },

  row( area , busy ) {
    return Dom.el( "tr" , { attrs: { "data-key": String( area.id ) } , children: [
      Dom.el( "td" , { class: "text-break" , text: area.name } ),
      Dom.el( "td" , { children: this.status( area ) } ),
      Dom.el( "td" , { text: area.ready ? area.places.toLocaleString() : "" } ),
      Dom.el( "td" , { children: area.ready ? [ Dom.when( area.finished_at ) ] : [] } ),
      Dom.el( "td" , { children: [ Dom.rowActions( area.name , [
        this.button( "place_areas.refresh_button" , "btn-outline-secondary" , busy , () => this.send( area , "refresh" ) ),
        this.button( "place_areas.delete_button" , "btn-outline-danger" , area.downloading , async () => {
          if ( await Dom.confirm( Search.fill( "place_areas.delete_confirm" , { name: area.name } ) ) ) await this.send( area , "delete" );
        } ),
      ] ) ] } ),
    ] } );
  },

  status( area ) {
    if ( area.downloading ) {
      return [ Dom.el( "div" , { class: "small" , text: Search.fill( "place_areas.downloading" , { percent: area.percent } ) } ),
               Dom.el( "progress" , { attrs: { max: "100" , value: String( area.percent ) , "aria-label": area.name } } ) ];
    }
    const badge = area.ready ? Dom.badge( I18n.get( "place_areas.ready" ) , "success" ) : Dom.badge( I18n.get( "place_areas.not_ready" ) , "warning" );
    return area.error ? [ badge , Dom.el( "div" , { class: "small text-danger mt-1" , text: area.error } ) ] : [ badge ];
  },

  button( key , tone , off , press ) {
    const button = Dom.el( "button" , { class: "btn btn-sm " + tone , text: I18n.get( key ) , attrs: { type: "button" } , on: { click: press } } );
    button.disabled = off;
    return button;
  },

  async send( area , action ) {
    try {
      this.render( await Api.post( this.path + "/" + area.id + "/" + action ) );
    } catch ( error ) { App.showError( error.message ); }
  },
};
