import csv
import os
import re
from datetime import datetime
import requests
import concurrent.futures
import json
from selectolax.parser import HTMLParser

CACHE_FILE = 'data/url_cache.json'

def clean_filename(s):
    # Remove invalid characters and limit length
    s = re.sub(r'[^\w\s-]', '', s).strip().lower()
    s = re.sub(r'[-\s]+', '-', s)
    return s[:50]

def clean_commentary(text):
    if not text:
        return ""
    lines = text.split('\n')
    cleaned_lines = []
    for line in lines:
        line = line.strip() # Remove whitespace mostly to handle the '""' check cleanly
        if line == '""':
            cleaned_lines.append("")
        else:
            # Strip potential leading/trailing quotes that are artifacts
            # We strip ONLY if the line has content.
            if line:
                 cleaned_lines.append(line.strip('"'))
            else:
                 cleaned_lines.append("")
    return '\n'.join(cleaned_lines)

def autolink_text(text):
    if not text:
        return ""
    
    # Regex for finding URLs. 
    # Starts with http/https
    # Matches characters that are valid in URLs.
    url_pattern = re.compile(r'(https?://[^\s]+)')
    
    def replace_url(match):
        url = match.group(0)
        # Strip common trailing punctuation that might be part of the sentence
        trailing_punctuation = ""
        while url and url[-1] in '.,;:!?)]':
            trailing_punctuation = url[-1] + trailing_punctuation
            url = url[:-1]
        
        if not url: 
            return match.group(0)
            
        return f"[{url}]({url}){trailing_punctuation}"

    return url_pattern.sub(replace_url, text)

class URLResolver:
    def __init__(self):
        self.cache = {}
        if os.path.exists(CACHE_FILE):
            try:
                with open(CACHE_FILE, 'r') as f:
                    loaded_cache = json.load(f)
                    for k, v in loaded_cache.items():
                        if k != v:
                            self.cache[k] = v
            except json.JSONDecodeError:
                pass
        
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
        })

    def resolve(self, url):
        if not url or 'lnkd.in' not in url:
            return url
        
        if url in self.cache:
            return self.cache[url]

        try:
            response = self.session.get(url, allow_redirects=True, timeout=15)
            
            if "external_link_redirect_interstitial" in response.text or "artdeco-button" in response.text:
                tree = HTMLParser(response.text)
                link_tag = tree.css_first('a[data-tracking-control-name="external_url_click"]')
                if link_tag and link_tag.attributes.get('href'):
                    final_url = link_tag.attributes['href']
                else:
                    link_tag = tree.css_first('a.artdeco-button--tertiary')
                    if link_tag and link_tag.attributes.get('href'):
                         final_url = link_tag.attributes['href']
                    else:
                         final_url = response.url
                         print(f"Warning: Could not extract link from interstitial for {url}")
            else:
                final_url = response.url
            
            self.cache[url] = final_url
            return final_url
        except Exception as e:
            print(f"Error resolving {url}: {e}")
            return url

    def save_cache(self):
        with open(CACHE_FILE, 'w') as f:
            json.dump(self.cache, f, indent=2)

def extract_urls(text):
    if not text:
        return []
    return re.findall(r'https://lnkd\.in/[\w-]+', text)

def main():
    csv_file = 'data/Shares.csv'
    output_dir = 'data/posts'
    
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    resolver = URLResolver()
    
    # First pass: Collect all URLs to resolve
    urls_to_resolve = set()
    rows = []
    
    with open(csv_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)
            urls_to_resolve.update(extract_urls(row.get('ShareCommentary', '')))
            if 'lnkd.in' in row.get('SharedUrl', ''):
                urls_to_resolve.add(row['SharedUrl'])
            if 'lnkd.in' in row.get('MediaUrl', ''):
                urls_to_resolve.add(row['MediaUrl'])

    # Remove already cached
    urls_to_resolve_list = [u for u in urls_to_resolve if u not in resolver.cache]
    
    print(f"Found {len(urls_to_resolve_list)} new URLs to resolve (out of {len(urls_to_resolve)} total)...")
    
    # Resolve in parallel
    if urls_to_resolve_list:
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            future_to_url = {executor.submit(resolver.resolve, url): url for url in urls_to_resolve_list}
            completed = 0
            for future in concurrent.futures.as_completed(future_to_url):
                completed += 1
                if completed % 10 == 0:
                    print(f"Resolved {completed}/{len(urls_to_resolve_list)} URLs")
        
        resolver.save_cache()

    # Second pass: Process and write files
    print("Generating Markdown files...")
    for index, row in enumerate(rows):
        date_str = row.get('Date', '')
        share_link = row.get('ShareLink', '')
        commentary = row.get('ShareCommentary', '')
        shared_url = row.get('SharedUrl', '')
        media_url = row.get('MediaUrl', '')
        visibility = row.get('Visibility', '')
        
        # Clean the commentary text first
        commentary = clean_commentary(commentary)

        # Replace URLs in commentary (resolve them)
        def replace_match(match):
            return resolver.cache.get(match.group(0), match.group(0))
        
        commentary = re.sub(r'https://lnkd\.in/[\w-]+', replace_match, commentary)
        
        # Auto-link URLs in commentary
        commentary = autolink_text(commentary)

        # Resolve field URLs
        shared_url = resolver.cache.get(shared_url, shared_url)
        media_url = resolver.cache.get(media_url, media_url)

        # Parse date
        try:
            date_obj = datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
            formatted_date = date_obj.strftime('%Y-%m-%d')
            filename_date = date_obj.strftime('%Y-%m-%d')
        except ValueError:
            formatted_date = date_str
            filename_date = f"unknown-date-{index}"

        # Create a title/slug from the commentary
        slug_source = commentary.split('\n')[0]
        slug_source = re.sub(r'http\S+', '', slug_source)
        slug_source = re.sub(r'\[.*?\]\(.*?\)', '', slug_source) # Remove markdown links from slug
        slug = clean_filename(slug_source)
        
        if not slug:
            slug = f"post-{index}"
        
        filename = f"{filename_date}-{slug}.md"
        filepath = os.path.join(output_dir, filename)
        
        md_content = "---\n"
        md_content += f"date: {formatted_date}\n"
        if share_link:
            md_content += f"link: {share_link}\n"
        if shared_url:
            md_content += f"shared_url: {shared_url}\n"
        if media_url:
            md_content += f"media_url: {media_url}\n"
        if visibility:
            md_content += f"visibility: {visibility}\n"
        md_content += "---\n\n"
        
        md_content += commentary
        
        counter = 1
        while os.path.exists(filepath):
            filename = f"{filename_date}-{slug}-{counter}.md"
            filepath = os.path.join(output_dir, filename)
            counter += 1

        with open(filepath, 'w', encoding='utf-8') as md_file:
            md_file.write(md_content)
            
    print(f"Conversion complete. Files saved in '{output_dir}/'")

if __name__ == "__main__":
    main()