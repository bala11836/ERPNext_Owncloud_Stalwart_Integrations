"""Drive's calls from the server itself (P198). Drive's own address refuses an app token, so a tool that signs in with one goes to
the loopback port of Drive's container: `files_host_url` in the private profile, for example http://127.0.0.1:9200.
"""


def direct(url, profile, public=None):
    """`url` at Drive's own address (`public`, else the profile's `files_url`), at the loopback port when the profile names it."""
    public, local = (public or profile['files_url']).rstrip('/'), (profile.get('files_host_url') or '').rstrip('/')
    return local + url[len(public):] if local and url.startswith(public + '/') else url
