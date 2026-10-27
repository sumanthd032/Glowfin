// Checks the built site: every link to one of its own pages must reach a page, every #fragment
// must name an id on that page, and every image a page names for link previews (og:image) must
// exist. Usage: node scripts/check-links.mjs dist
import { readFileSync, readdirSync, statSync, existsSync } from 'node:fs';
import { join, relative } from 'node:path';

const root = process.argv[2] ?? 'dist';
const base = process.env.BASE_PATH ?? '/Glowfin/';
const site = process.env.SITE_URL ?? 'https://sumanthd032.github.io';

function* pages(dir) {
	for (const name of readdirSync(dir)) {
		const path = join(dir, name);
		if (statSync(path).isDirectory()) yield* pages(path);
		else if (name.endsWith('.html')) yield path;
	}
}

// The file a site path is served from, or null.
function served(path) {
	const target = join(root, decodeURIComponent(path));
	if (existsSync(target) && statSync(target).isFile()) return target;
	const index = join(target, 'index.html');
	return existsSync(index) ? index : null;
}

const ids = new Map();
const idsOf = (file) => {
	if (!ids.has(file)) {
		const html = readFileSync(file, 'utf8');
		ids.set(file, new Set([...html.matchAll(/\sid="([^"]+)"/g)].map((m) => m[1])));
	}
	return ids.get(file);
};

const broken = new Map();
for (const page of pages(root)) {
	const html = readFileSync(page, 'utf8');
	// Preview images are named by their full address.
	for (const [tag] of html.matchAll(/<meta\s[^>]*(?:og|twitter):image[^>]*>/g)) {
		const image = tag.match(/content="([^"]+)"/)?.[1] ?? '';
		if (image.startsWith(site + base) && !served(image.slice((site + base).length))) {
			if (!broken.has(image)) broken.set(image, new Set());
			broken.get(image).add(relative(root, page));
		}
	}
	for (const [, href] of html.matchAll(/\shref="([^"]+)"/g)) {
		if (!href.startsWith(base)) continue;
		const url = new URL(href, 'https://site.invalid');
		const file = served(url.pathname.slice(base.length));
		const fragment = decodeURIComponent(url.hash.slice(1));
		// #search is handled by a script on the docs pages, not an id.
		const ok = file && (!fragment || fragment === 'search' || !file.endsWith('.html') || idsOf(file).has(fragment));
		if (!ok) {
			if (!broken.has(href)) broken.set(href, new Set());
			broken.get(href).add(relative(root, page));
		}
	}
}

for (const [href, from] of broken) {
	const list = [...from].sort();
	console.log(`${href}  (from ${list.slice(0, 3).join(', ')}${list.length > 3 ? ` and ${list.length - 3} more` : ''})`);
}
if (broken.size) {
	console.error(`${broken.size} broken link${broken.size === 1 ? '' : 's'}.`);
	process.exit(1);
}
console.log('All internal links resolve.');
