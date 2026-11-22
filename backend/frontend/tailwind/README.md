# Portal CSS build

`../../core/static/portal/css/portal.css` is **generated and committed**, so deploys and the Docker
build need no Node. Rebuild it whenever you add or change Tailwind classes in any template
(`backend/templates/**`, `backend/frontend/templates/**`) or edit `input.css`:

```bash
cd backend/frontend/tailwind
npm install        # first time only (installs tailwindcss 3.4, ~10s)
npm run build      # writes core/static/portal/css/portal.css (minified)
npm run watch      # while developing
```

Commit the regenerated `portal.css` together with the template change.

HTMX 1.9.12 is vendored at `core/static/portal/js/htmx.min.js` (BSD-2-Clause), so no page loads anything
from a CDN. To upgrade: download the new `dist/htmx.min.js` from the htmx release and replace the file.
