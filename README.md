# Wolfe Design Build website

Static site for [wolfedesignbuildhawaii.com](https://www.wolfedesignbuildhawaii.com), served by GitHub Pages from the `docs/` folder.

## How it's put together

```
content/site.json    All page copy, contact details, service areas, FAQ, team, launch blockers
content/homes.json   One entry per home: facts, story, details, photo list
static/              Copied into the site as-is (CSS, JS, images)
  assets/css/site.css
  assets/js/site.js
  assets/brand/        The company logo (dark and light versions), made from the supplied PNG
  assets/fonts/        Self-hosted fonts and their license texts
  assets/img/homes/<home-slug>/<photo>.jpg
  assets/img/team/<name>.jpg
build.py             Turns content + static into finished pages
docs/                Build output. This is what GitHub Pages publishes.
```

## Test copy or live site

Right now this repo publishes a **test copy** at the github.io address. The real domain
still points at the old site.

- **Test copy:** `python3 build.py --staging`. No `CNAME` file, and every page tells search
  engines to stay away. Use this until the content is real.
- **Live site:** `python3 build.py`. Writes `CNAME` for www.wolfedesignbuildhawaii.com and
  lets search engines in. It refuses to build while any sample home, yellow "needs
  content" marker, or open question in the `launch_blockers` list (in `content/site.json`)
  is left, so unfinished content cannot go live by accident. Clear a blocker by settling
  it and deleting its line.

## Making a change

1. Edit `content/*.json` (copy, homes) or `static/` (styles, scripts, photos).
2. Run `python3 build.py --staging` (or `python3 build.py` once the site is live).
3. Commit everything, including `docs/`, and push. GitHub Pages updates in a minute or two.

The build prints a list of anything still missing (any value left as `null` shows on the
page as a yellow marker). `python3 build.py --staging --strict` runs the live build's
checks without building the live site.

## Safety checks built in

- **Photos:** the build stops if any photo carries GPS location data. These are private
  homes. Strip the metadata, then rebuild. (Needs Pillow: `pip install pillow`.)
- **Security policy:** every page carries a Content-Security-Policy that only allows this
  site's own files, one known inline script, and the form service. Nothing loads from
  other companies' servers. Fonts are served from `static/assets/fonts/`.
- **Links:** `form_endpoint` and `bdh_url` must be `https://` addresses or the build stops.
- **Contact form:** has a hidden spam-trap field and length limits. The form service's own
  spam filter is the main defense.
- **Old addresses:** `/team-1` from the old site forwards to `about.html`. Add others to
  `OLD_ADDRESSES` in `build.py`.
- GitHub Pages cannot set HTTP headers, so the policy is a `<meta>` tag. That covers
  scripts, styles, images, fonts and forms. It cannot stop another site from framing this
  one (that needs a header, which would take a proxy such as Cloudflare in front).

## Adding a home

Add an entry to `content/homes.json` (copy an existing one), drop its photos into
`static/assets/img/homes/<slug>/` named to match the `photos` list, and rebuild. The home
page chooser, the Homes page, the filters, the sitemap and the previous/next links all
update on their own.

Optional per home:
- `alts`: a description of each photo, for screen readers and search engines.
- `layout`: the gallery tile shape for each photo, so portrait and landscape shots both fit.
  `a` wide, `b` tall, `d` half width, `e` full width. Each row should add up to the full
  width (a+b, d+d, b+b+b, e).
- `photo_credit`: the photographer, credited under the gallery and in photo captions.
  The build keeps the photographer's copyright tag inside every resized copy.

## What the build generates

- Every page, with its own title, description, canonical URL and Open Graph tags
- Structured data: GeneralContractor (home, contact), BreadcrumbList (inner pages), FAQPage (FAQ)
- `sitemap.xml`, `robots.txt`, `404.html`, `CNAME` (live only), `.nojekyll`
- Site icons (`favicon.ico`, `icon-192.png`, `apple-touch-icon.png`) and a redirect page
  for each old address

## Preview

`python3 build.py --preview` builds into `_preview/` for the Claude artifact preview. The only
differences: the form doesn't send, and the home page is stripped of its outer document tags.
