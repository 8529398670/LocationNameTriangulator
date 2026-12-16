// API keys for the search providers. "Search provider keys" on Account holds a
// person's own; "Shared keys" on the owner's Search data screen holds the ones
// everyone uses, and says per provider whether people may ("shared") or must
// bring their own ("own").
//
// A key is never sent back: a row shows that one is set and its last four
// characters. So removing one cannot be undone, and asks first.
const ProviderKeys = {
  me: null,
  mine: "/api/account/provider-keys",
  shared: "/api/owner/provider-keys",

  async init( me ) {
    this.me = me;
    const loading = [];
    // Control holds no account's own keys, and a viewer may not save one.
    this.ownCard = !me.viewing && me.scope !== "c" && me.role !== "viewer";
    if ( this.ownCard ) {
      Dom.show( Dom.get( "provider-keys-card" ) , true );
      loading.push( this.loadMine() );
    }
    if ( me.is_owner ) {
      Dom.show( Dom.get( "search-data-panel" ) , true );
      loading.push( this.loadShared() );
    }
    await Promise.all( loading );
  },

  async loadMine() {
    this.renderMine( await Api.request( this.mine ) );
  },

  async loadShared() {
    this.renderShared( await Api.request( this.shared ) );
  },

  fillTable( id , rows ) {
    Dom.swap( Dom.get( id ).tBodies[ 0 ] , ...rows );
    Pager.label( id );
  },

  renderMine( reply ) {
    this.fillTable( "provider-keys-table" , reply.providers.map( ( provider ) => this.row( provider , this.status( provider ) , {
      path: this.mine , confirm: "provider_keys.remove_confirm" , changed: ( next ) => { this.renderMine( next ); return Search.load(); } ,
    } ) ) );
  },

  renderShared( reply ) {
    this.fillTable( "shared-keys-table" , reply.providers.map( ( provider ) => this.row( provider , this.policy( provider ) , {
      path: this.shared , confirm: "provider_keys.shared_remove_confirm" , changed: ( next ) => this.afterShared( next ) ,
    } ) ) );
  },

  // A shared key or policy changes which key this person's own searches use.
  async afterShared( reply ) {
    this.renderShared( reply );
    await Promise.all( [ Search.load() , this.ownCard ? this.loadMine() : null ] );
  },

  status( provider ) {
    const tones = { yours: "success" , shared: "info" , none: "warning" };
    const children = [ Dom.badge( I18n.get( "provider_keys.using_" + provider.using ) , tones[ provider.using ] ) ];
    if ( provider.policy === "own" && !this.me.is_owner ) {
      children.push( Dom.el( "div" , { class: "small text-body-secondary mt-1" , text: I18n.get( "provider_keys.own_note" ) } ) );
    }
    return children;
  },

  policy( provider ) {
    const select = Dom.el( "select" , {
      class: "form-select form-select-sm w-auto",
      attrs: { "aria-label": Search.fill( "provider_keys.policy_label" , { provider: provider.name } ) },
      children: [ "shared" , "own" ].map( ( mode ) => Dom.el( "option" , { text: I18n.get( "provider_keys.policy_" + mode ) , attrs: { value: mode } } ) ),
      on: { change: () => this.setPolicy( provider , select.value , select ) },
    } );
    select.value = provider.policy;
    return [ select ];
  },

  async setPolicy( provider , mode , select ) {
    const save = async ( policy ) => this.afterShared( await Api.post( this.shared + "/" + provider.id + "/policy" , { policy: policy } ) );
    try {
      await Undo.run( { label: I18n.get( "undo.key_policy" ) , toast: true , do: () => save( mode ) , undo: () => save( provider.policy ) } );
    } catch ( error ) {
      select.value = provider.policy;
      App.showError( error.message );
    }
  },

  row( provider , middle , card ) {
    return Dom.el( "tr" , { attrs: { "data-key": provider.id } , children: [
      Dom.el( "td" , { children: [
        Dom.el( "div" , { class: "fw-semibold" , text: provider.name } ),
        Dom.el( "div" , { class: "small text-body-secondary" , text: provider.allowance } ),
        Dom.el( "a" , { class: "small" , text: I18n.get( "provider_keys.get_key" ) , attrs: { href: provider.site , target: "_blank" , rel: "noopener noreferrer" } } ),
      ] } ),
      Dom.el( "td" , { children: middle } ),
      Dom.el( "td" , { children: this.keyCell( provider , card ) } ),
    ] } );
  },

  keyCell( provider , card ) {
    const path = card.path + "/" + provider.id;
    const input = Dom.el( "input" , { class: "form-control form-control-sm" , attrs: {
      type: "password" , autocomplete: "off" , spellcheck: "false" , maxlength: "400" ,
      placeholder: I18n.get( "provider_keys.placeholder" ) , "aria-label": Search.fill( "provider_keys.key_label" , { provider: provider.name } ) ,
    } } );
    const form = Dom.el( "form" , { class: "input-group input-group-sm" , attrs: { autocomplete: "off" } , children: [
      input , Dom.el( "button" , { class: "btn btn-sm btn-outline-primary" , attrs: { type: "submit" } , text: I18n.get( "ui.save" ) } ) ,
    ] } );
    Dom.onSubmit( form , async ( event ) => {
      event.preventDefault();
      if ( input.value.trim() === "" ) {
        input.focus();
        return;
      }
      try {
        const reply = await Api.post( path , { key: input.value.trim() } );
        Dom.toast( I18n.get( "ui.saved" ) , "ok" );
        await card.changed( reply );
      } catch ( error ) { App.showError( error.message ); }
    } );
    if ( !provider.key_set ) return [ form ];
    return [ form , Dom.el( "div" , { class: "d-flex align-items-center gap-2 mt-1" , children: [
      Dom.el( "span" , { class: "small text-body-secondary" , text: Search.fill( "provider_keys.key_set" , { hint: provider.key_hint } ) } ),
      Dom.el( "button" , {
        class: "btn btn-sm btn-outline-danger",
        attrs: { type: "button" , "aria-label": Search.fill( "provider_keys.remove_label" , { provider: provider.name } ) },
        text: I18n.get( "provider_keys.remove_button" ),
        on: { click: async () => {
          if ( !( await Dom.confirm( Search.fill( card.confirm , { provider: provider.name } ) ) ) ) return;
          try {
            await card.changed( await Api.post( path + "/delete" ) );
          } catch ( error ) { App.showError( error.message ); }
        } },
      } ),
    ] } ) ];
  },
};
