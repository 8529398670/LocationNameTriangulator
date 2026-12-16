# Location Name Triangulator

Name a few things you can see, such as a Walgreens, a Family Dollar and a coffee
shop, and the app lists the spots in an area where they are close together. Each
spot has its coordinates, a copy button, and Google Maps and Apple Maps links.

## Run it

```bash
scripts/run.sh      # http://127.0.0.1:26139
scripts/login.sh    # in another terminal: a login link for the owner
```

In Docker, with the same port:

```bash
docker/run.sh
docker/login.sh
```

`config/config.yaml` configures both. Before putting it on the internet, set
`server.public_url` and turn `server.secure_cookies` on. Browsers only offer
"Near me" over https or on localhost.

## Search providers

Each person picks one on the Search screen, and the choice is saved. Metric or
standard units are picked on the Account screen.

| Provider | Key | Most places per landmark |
|---|---|---|
| Google Maps | yes | 60, one billed request per 20 |
| TomTom | yes | 100 |
| Mapbox | yes | 40, four requests |
| SerpApi (Google Maps) | yes | 20, one search of the plan |
| OpenStreetMap | no | 200; its public servers are often busy |
| Downloaded places | no | only in areas the owner has downloaded |

Owner > Search data holds the shared keys (stored in `config/config.yaml`,
which is not committed), says per provider whether everyone may use them, and
downloads areas from [Overture Maps](https://overturemaps.org). Dayton is about
3 MB and Ohio about 65 MB. `places.download_max_mb` refuses anything larger than
1000 MB. A person can add their own key on the Account screen.

## Where things are

- `app/places/`: the providers, the downloads, and `triangulate.py`, which finds the spots
- `static/js/search.js`: the Search screen
- `static/js/spot_map.js`: the map on each result. The browser fetches its pictures from
  OpenStreetMap's tile server, which therefore sees the area being looked at
- `config/language.yaml`: all the text
- `misc/icon.svg`: the app icon. `static/icon.png` is made from it, and every icon the
  app serves comes from that PNG
- `config/api.md`, `config/mcp.md`: the API and the MCP tools, written by `scripts/api_docs.sh`

Downloaded places are left out of backups, since they can be downloaded again.
