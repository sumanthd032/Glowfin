// Links written from the site root ("/docs/quickstart/") get the base path the site is served
// under (GitHub Pages serves it from /<repository>/), so pages can link without knowing it.
import { visit } from 'unist-util-visit';

export default function remarkBaseLinks({ base = '/' } = {}) {
	const prefix = base.replace(/\/$/, '');
	return (tree) => {
		if (!prefix) return;
		visit(tree, ['link', 'definition'], (node) => {
			if (typeof node.url === 'string' && node.url.startsWith('/') && !node.url.startsWith('//')) {
				if (!node.url.startsWith(`${prefix}/`)) node.url = `${prefix}${node.url}`;
			}
		});
	};
}
