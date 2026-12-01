# Chandu — Personal Portfolio

A simple, fast static website with two tabs:

- **Portfolio** (`index.html`) — intro, about, projects, experience, contact
- **Photography** (`photography.html`) — filterable gallery with a full-screen lightbox

No build step: just HTML, CSS and a little JavaScript. Includes light/dark mode and works on phones.

## Customize

| What | Where |
|------|-------|
| Your name, bio, skills, projects, experience, links | `index.html` |
| Your photos | Put files in `images/photos/`, then list them in `js/photos.js` |
| Colors & fonts | Top of `css/style.css` (`:root` variables) |

Photo entry example (`js/photos.js`):

```js
{ src: "images/photos/sunset.jpg", title: "Golden Hour", category: "Landscape" },
```

Categories automatically become filter buttons on the Photography tab.

## Preview locally

Open `index.html` in a browser, or run:

```bash
python3 -m http.server 8000
# then visit http://localhost:8000
```

## Publish free with GitHub Pages

1. Merge this into your default branch.
2. Repo **Settings → Pages → Build and deployment → Deploy from a branch**, choose `main` / `root`.
3. Your site will be live at `https://<your-username>.github.io/<repo-name>/`.
