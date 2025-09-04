def pluralize_role_name(role: str) -> str:
    """Return a pluralized form of a role name for use as a Django Group name.

    Rules (in order):
    1. Trim whitespace; return early if empty.
    2. Irregular / invariant mapping (case-insensitive lookup, returns canonical form):
       Person->People, Man->Men, Woman->Women, Child->Children, Staff->Staff,
       Administrator->Administrators, Cashier->Cashiers.
    3. Words ending in s/x/z/ch/sh → add 'es' (e.g. Boss -> Bosses, Branch -> Branches).
    4. Consonant + 'y' ending → replace 'y' with 'ies' (e.g. Secretary -> Secretaries).
    5. Ending in 'fe' → replace with 'ves' (e.g. Life -> Lives); ending single 'f' → 'ves'.
    6. Default → append 's'.

    Keeps original capitalization except where irregular mapping supplies canonical plural.
    """
    if not role:
        return role
    word = role.strip()
    if not word:
        return word

    irregular = {
        'person': 'People',
        'man': 'Men',
        'woman': 'Women',
        'child': 'Children',
        'staff': 'Staff',  # invariant plural
        'administrator': 'Administrators',
        'cashier': 'Cashiers',
    }
    lower = word.lower()
    if lower in irregular:
        return irregular[lower]

    # Rule 3: s, x, z, ch, sh endings
    for suffix in ('s', 'x', 'z', 'ch', 'sh'):
        if lower.endswith(suffix):
            return word + 'es'

    # Rule 4: consonant + y
    if lower.endswith('y') and len(word) > 1 and word[-2].lower() not in 'aeiou':
        return word[:-1] + 'ies'

    # Rule 5: fe / f -> ves
    if lower.endswith('fe'):
        return word[:-2] + 'ves'
    if lower.endswith('f') and not lower.endswith('ff'):
        return word[:-1] + 'ves'

    return word + 's'


def singularize_group_name(group: str) -> str:
    """Return a best-effort singular form of a Django Group name to derive a Role.

    Mirrors (loosely) the pluralization rules in pluralize_role_name and handles
    a small set of irregulars. Keeps Title Case for compatibility with Roles.clean().

    Heuristics (ordered):
    1. Strip whitespace; early return if empty.
    2. Irregular mapping (case-insensitive): People->Person, Men->Man, Women->Woman,
       Children->Child, Staff->Staff, Administrators->Administrator, Cashiers->Cashier.
    3. 'ies' -> 'y' (e.g., Secretaries -> Secretary)
    4. 'ves' -> 'f' (Lives -> Lif(e) heuristic -> Life). We attempt 'fe' if resulting word
       would otherwise end with a single consonant + 'f'. For common cases (Lives, Wives),
       replace with 'fe'; default fallback 'f'.
    5. Words ending with es where original likely added for s/x/z/ch/sh -> drop 'es'.
    6. Trailing singular 's' -> drop it (excluding double 'ss').
    7. Return unchanged if no rule matched.
    """
    if not group:
        return group
    word = group.strip()
    if not word:
        return word

    lower = word.lower()
    irregular = {
        'people': 'Person',
        'men': 'Man',
        'women': 'Woman',
        'children': 'Child',
        'staff': 'Staff',
        'administrators': 'Administrator',
        'cashiers': 'Cashier',
    }
    if lower in irregular:
        return irregular[lower]

    # ies -> y
    if lower.endswith('ies') and len(word) > 3:
        return (word[:-3] + 'y').title()

    # ves -> (fe|f)
    if lower.endswith('ves') and len(word) > 3:
        stem = word[:-3]
        # If stem ends with a vowel, append 'f'; else assume original was 'fe'
        if stem and stem[-1].lower() in 'aeiou':
            return (stem + 'f').title()
        return (stem + 'fe').title()

    # es removal for sibilant plurals
    for suffix in ('es',):
        if lower.endswith(suffix) and len(word) > 2:
            base = word[:-2]
            # Check endings that normally take 'es'
            if base.lower().endswith(('s', 'x', 'z', 'ch', 'sh')):
                return base.title()

    # simple trailing s
    if lower.endswith('s') and not lower.endswith('ss') and len(word) > 1:
        return word[:-1].title()

    return word.title()


def generate_role_abbr(role: str) -> str:
    """Generate abbreviation from a role/group name using first + middle + last letters.

    Rules:
    - Remove spaces / non-alphabetic chars for calculation.
    - If length >= 3: abbreviation = first char + middle char (floor) + last char.
    - If length == 2: first + last (same letters).
    - If length == 1: just that letter.
    - Result is lowercase (example: 'Cleaners' -> 'cns').
    - For multi-word names we treat the concatenated string ("Head Of Department" -> 'hod').
    """
    if not role:
        return ''
    import re
    letters_only = ''.join(re.findall(r'[A-Za-z]', role))
    if not letters_only:
        return ''
    s = letters_only.lower()
    n = len(s)
    if n == 1:
        return s
    if n == 2:
        return s[0] + s[1]
    middle_index = n // 2
    return s[0] + s[middle_index] + s[-1]


def assign_user_role_group(profile):
    """Ensure the profile.user is a member of the group derived from profile.role.

    Safe to call multiple times (idempotent). Returns the target group name or None.
    """
    from django.contrib.auth.models import Group  # local import to avoid early Django setup issues
    role = getattr(profile, 'role', None)
    if not role or not getattr(role, 'role', None):
        return None
    role_name = role.role.strip()
    if not role_name:
        return None
    group_name = pluralize_role_name(role_name)
    target_group, _ = Group.objects.get_or_create(name=group_name)
    user = profile.user
    if not user.groups.filter(pk=target_group.pk).exists():
        user.groups.add(target_group)
    return group_name


def anonymize_ip(ip: str) -> str:
    """Return a hashed / truncated representation of an IP for privacy-aware logging.

    For IPv4: keep first two octets, hash the remainder.
    For IPv6: keep first 4 hextets, hash remainder.
    If invalid or empty, returns 'unknown'.
    """
    import hashlib
    if not ip:
        return 'unknown'
    ip = ip.strip()
    if ':' in ip:  # IPv6
        parts = ip.split(':')
        keep = ':'.join(parts[:4])
        remainder = ':'.join(parts[4:])
        digest = hashlib.sha256(remainder.encode('utf-8')).hexdigest()[:10]
        return f'{keep}::{digest}'
    if '.' in ip:  # IPv4
        parts = ip.split('.')
        if len(parts) != 4:
            return 'unknown'
        keep = '.'.join(parts[:2])
        remainder = '.'.join(parts[2:])
        digest = hashlib.sha256(remainder.encode('utf-8')).hexdigest()[:8]
        return f'{keep}.x.x-{digest}'
    return 'unknown'


def get_request_meta(request):
    """Extract metadata for audit logging."""
    ip = request.META.get('REMOTE_ADDR') or request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
    ua = request.META.get('HTTP_USER_AGENT', 'unknown')[:120]
    # Return full IP for better security analysis
    return ip or 'unknown', ua


def parse_user_agent(ua_string: str) -> dict:
    """Parse User Agent string to extract browser and OS information.
    
    Returns a dictionary with 'browser', 'version', 'os', and 'device' keys.
    """
    if not ua_string or ua_string == 'unknown':
        return {
            'browser': 'Unknown',
            'version': '',
            'os': 'Unknown',
            'device': 'Unknown'
        }
    
    ua = ua_string.lower()
    browser = 'Unknown'
    version = ''
    os_name = 'Unknown'
    device = 'Desktop'
    
    # Detect Operating System
    if 'windows nt 10.0' in ua:
        os_name = 'Windows 10/11'
    elif 'windows nt 6.3' in ua:
        os_name = 'Windows 8.1'
    elif 'windows nt 6.2' in ua:
        os_name = 'Windows 8'
    elif 'windows nt 6.1' in ua:
        os_name = 'Windows 7'
    elif 'windows' in ua:
        os_name = 'Windows'
    elif 'mac os x' in ua or 'macos' in ua:
        if 'iphone' in ua:
            os_name = 'iOS'
            device = 'Mobile'
        elif 'ipad' in ua:
            os_name = 'iPadOS'
            device = 'Tablet'
        else:
            os_name = 'macOS'
    elif 'android' in ua:
        os_name = 'Android'
        device = 'Mobile' if 'mobile' in ua else 'Tablet'
    elif 'linux' in ua:
        os_name = 'Linux'
    elif 'ubuntu' in ua:
        os_name = 'Ubuntu'
    elif 'fedora' in ua:
        os_name = 'Fedora'
    
    # Detect Browser
    if 'edg/' in ua:
        browser = 'Microsoft Edge'
        try:
            version = ua.split('edg/')[1].split(' ')[0].split('.')[0]
        except:
            version = ''
    elif 'chrome/' in ua and 'chromium' not in ua:
        browser = 'Google Chrome'
        try:
            version = ua.split('chrome/')[1].split(' ')[0].split('.')[0]
        except:
            version = ''
    elif 'firefox/' in ua:
        browser = 'Mozilla Firefox'
        try:
            version = ua.split('firefox/')[1].split(' ')[0].split('.')[0]
        except:
            version = ''
    elif 'safari/' in ua and 'chrome' not in ua:
        browser = 'Safari'
        try:
            version = ua.split('version/')[1].split(' ')[0].split('.')[0]
        except:
            version = ''
    elif 'opera/' in ua or 'opr/' in ua:
        browser = 'Opera'
        try:
            if 'opr/' in ua:
                version = ua.split('opr/')[1].split(' ')[0].split('.')[0]
            else:
                version = ua.split('opera/')[1].split(' ')[0].split('.')[0]
        except:
            version = ''
    elif 'chromium/' in ua:
        browser = 'Chromium'
        try:
            version = ua.split('chromium/')[1].split(' ')[0].split('.')[0]
        except:
            version = ''
    elif 'curl/' in ua:
        browser = 'cURL'
        try:
            version = ua.split('curl/')[1].split(' ')[0]
        except:
            version = ''
    elif 'postman' in ua:
        browser = 'Postman'
    elif 'insomnia' in ua:
        browser = 'Insomnia'
    elif 'python' in ua:
        browser = 'Python'
    elif 'node' in ua:
        browser = 'Node.js'
    
    return {
        'browser': browser,
        'version': version,
        'os': os_name,
        'device': device
    }
