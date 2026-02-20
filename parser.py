import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse, urljoin
import time
import random
import json
import sys

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0.0.0 Safari/537.36'
}

# Delay between requests (seconds) - randomized between MIN_DELAY and MAX_DELAY
MIN_DELAY = 1.0
MAX_DELAY = 3.0


def safe_get(session, url):
    try:
        resp = session.get(url, timeout=15)
        if resp.status_code != 200:
            print(f"Non-200 status for {url}: {resp.status_code}")
            return None
        # polite randomized delay after successful request to avoid being blocked
        delay = random.uniform(MIN_DELAY, MAX_DELAY)
        time.sleep(delay)
        return resp
    except Exception as e:
        print(f"Request failed for {url}: {e}")
        return None


def extract_text(el):
    return el.get_text(strip=True) if el else ''


def find_first(soup, selectors):
    for sel in selectors:
        elems = soup.select(sel)
        if elems:
            return elems
    return []


def normalize_link(base, link):
    if not link:
        return ''
    return urljoin(base, link)


def paginate_and_collect(base_url, session, item_selectors, name_selectors, price_selectors, link_selectors):
    """
    Attempts to paginate using a pattern. It will try to detect a working pagination scheme:
    - If base_url already contains "page=", it will replace that value.
    - Otherwise it will try '?page=N' or '/page/N/' styles.
    Stops when a page returns no items.
    """
    parsed = urlparse(base_url)
    base_without_query = base_url.split('?')[0]

    # candidate patterns (functions that given n -> url)
    def pattern_replace(n):
        if 'page=' in base_url:
            # replace existing page parameter
            # naive replace: find page=NUMBER and replace
            import re
            return re.sub(r'(page=)\d+', r'\1{}'.format(n), base_url)
        return None

    def pattern_query(n):
        sep = '&' if parsed.query else '?'
        return f"{base_without_query}{sep}page={n}"

    def pattern_path(n):
        return f"{base_without_query.rstrip('/')}/page/{n}/"

    patterns = [pattern_replace, pattern_query, pattern_path]

    # Try to find which pattern works for page 1 (or no pagination)
    chosen = None
    for pat in patterns:
        url1 = pat(1)
        if not url1:
            continue
        resp = safe_get(session, url1)
        if not resp:
            continue
        soup = BeautifulSoup(resp.content, 'lxml')
        items = find_first(soup, item_selectors)
        if items:
            chosen = pat
            break

    # If none patterns returned items, try the base url without pagination
    if chosen is None:
        resp = safe_get(session, base_url)
        if not resp:
            return []
        soup = BeautifulSoup(resp.content, 'lxml')
        items = find_first(soup, item_selectors)
        if items:
            chosen = lambda n: base_url if n == 1 else None
        else:
            # nothing found on this site
            return []

    results = []
    page = 1
    while True:
        target_url = chosen(page)
        if not target_url:
            break

        print(f"Fetching: {target_url}")
        resp = safe_get(session, target_url)
        if not resp:
            break

        soup = BeautifulSoup(resp.content, 'lxml')
        items = find_first(soup, item_selectors)
        if not items:
            print(f"No items found on page {page} (url: {target_url}), stopping pagination.")
            break

        for item in items:
            # name
            name_el = None
            for sel in name_selectors:
                el = item.select_one(sel)
                if el and el.get_text(strip=True):
                    name_el = el
                    break

            # price
            price_el = None
            for sel in price_selectors:
                el = item.select_one(sel)
                if el and el.get_text(strip=True):
                    price_el = el
                    break

            # link
            link_el = None
            for sel in link_selectors:
                el = item.select_one(sel)
                if el and el.has_attr('href'):
                    link_el = el
                    break

            name = extract_text(name_el) if name_el else ''
            price = extract_text(price_el) if price_el else ''
            url = normalize_link(target_url, link_el['href'] if link_el else '')

            # Some product lists don't include price on the item; try to find global price within item
            if not price:
                # try any descendant that contains digits and currency symbols
                price_text_candidates = item.select('*')
                for cand in price_text_candidates:
                    txt = cand.get_text(strip=True)
                    if any(ch.isdigit() for ch in txt) and ('UAH' in txt or '₴' in txt or ' грн' in txt or 'грн' in txt or '$' in txt):
                        price = txt
                        break

            results.append({'name': name, 'price': price, 'url': url})

        page += 1

    return results


# Specific site parsers

def scrape_prohockey(session):
    base = 'https://prohockey.com.ua/catalog/skates-sr'

    # These selectors are common patterns across many e-commerce pages; we try multiple
    item_selectors = [
        'div.catalog-item',
        'div.product',
        'div.item',
        'div.tz-item',
        'li.product',
        'div.catalog__item',
        '.catalog-card',
        '.product-list-item'
    ]

    name_selectors = [
        'a.product-title',
        'a.catalog-item__title',
        'h3 a',
        'h2 a',
        '.title a',
        '.product-name a',
        'a'
    ]

    price_selectors = [
        '.price .value',
        '.price',
        '.catalog-item__price',
        '.woocommerce-Price-amount',
        '.tov_price',
        '.product-price'
    ]

    link_selectors = [
        'a.product-title',
        '.catalog-item__title a',
        'h3 a',
        'a'
    ]

    raw = paginate_and_collect(base, session, item_selectors, name_selectors, price_selectors, link_selectors)
    results = []
    for r in raw:
        results.append({
            'site': 'prohockey.com.ua',
            'name': r.get('name', ''),
            'price': r.get('price', ''),
            'url': r.get('url', '')
        })
    return results


def scrape_hockeyshans(session):
    base = 'https://hockeyshans.com.ua/category/2'

    item_selectors = [
        'div.product',
        'div.item',
        'li.product',
        'div.catalog-item',
        '.products .product',
        '.catalog__item'
    ]

    name_selectors = [
        'a.product-title',
        '.name a',
        'h3 a',
        'a'
    ]

    price_selectors = [
        '.price',
        '.product-price',
        '.woocommerce-Price-amount',
        '.amount'
    ]

    link_selectors = [
        'a.product-title',
        '.name a',
        'h3 a',
        'a'
    ]

    raw = paginate_and_collect(base, session, item_selectors, name_selectors, price_selectors, link_selectors)
    results = []
    for r in raw:
        results.append({
            'site': 'hockeyshans.com.ua',
            'name': r.get('name', ''),
            'price': r.get('price', ''),
            'url': r.get('url', '')
        })
    return results


def main():
    session = requests.Session()
    session.headers.update(HEADERS)

    all_products = []
    try:
        print('Scraping prohockey...')
        all_products.extend(scrape_prohockey(session))
    except Exception as e:
        print(f'Error scraping prohockey: {e}')

    try:
        print('Scraping hockeyshans...')
        all_products.extend(scrape_hockeyshans(session))
    except Exception as e:
        print(f'Error scraping hockeyshans: {e}')

    print(f'Total products found: {len(all_products)}')

    with open('products.json', 'w', encoding='utf-8') as f:
        json.dump(all_products, f, ensure_ascii=False, indent=2)

    print('Saved products.json')


if __name__ == '__main__':
    main()
