"""The vocabulary (the taxonomy): one list for what professionals do, and a reader for menu lines
(reference/taxonomy/, docs/product/TAXONOMY.md).

- Terms: the services tree (category > service > technique), expertise, occasions and salon facts,
  each with a stable key, a label, a URL slug, its words and what it replaced (`was`).
- Facets: what a menu line says besides its service (kind of line, visit, for whom, how much, length,
  area, level, how it's priced); together they decide which prices can be compared.
- classify_line(): one menu line, with its menu section and the business's kind, to its services and
  facets, with the words that said so. Local and deterministic: no model, no database. A line it can't
  place gets no service (it abstains) rather than a guess.

Everything that says what someone does reads this module: menus, prices, chips, filters, search, Match me.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Optional

import yaml

MAX_WORDS = 6                       # the longest phrase in the files, in words
# Prices that are one visit's price; the rest are kept and shown, never compared
COMPARABLE_BASIS = ('fixed', 'from', 'range')
COMPARABLE_LEVEL = ('unstated', 'stylist', 'senior')


# ---- Words: one way to write them, both in the files and in the text read ----

_SPELLING = {'colour': 'color', 'colours': 'colors', 'colouring': 'coloring', 'grey': 'gray', 'greys': 'grays',
             'favour': 'favor', 'centre': 'center', 'mani': 'manicure', 'pedi': 'pedicure', 'w': 'with', 'n': 'and'}


def _stem(token: str) -> str:
    """Plural to singular, the same on both sides (highlights: highlight, lashes: lash, eyebrows: eyebrow)."""
    if len(token) <= 3 or token.endswith(('ss', 'us', 'is')):
        return token
    if token.endswith('ies') and len(token) > 4:
        return token[:-3] + 'y'
    if token.endswith(('ches', 'shes', 'sses', 'xes')):
        return token[:-2]
    if token.endswith('s'):
        return token[:-1]
    return token


@lru_cache(maxsize=65536)
def tokens(text: str) -> tuple[str, ...]:
    """Lowercase words without accents, apostrophes or punctuation, singular, US spelling ("Women's
    Colour & Highlights" -> women color and highlight)."""
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode().lower()
    text = re.sub(r"['’`]", '', text).replace('&', ' and ').replace('+', ' plus ')
    out = []
    for tok in re.findall(r'[a-z]+|[0-9]+', text):          # "3pk": 3 pk, "k18": k 18
        tok = _SPELLING.get(tok, tok)
        out.append(_stem(tok))
    return tuple(out)


# ---- The files ----

@dataclass(frozen=True)
class Term:
    key: str
    kind: str                       # category | service | technique | expertise | occasion | fact
    label: str
    slug: str
    parent: Optional[str] = None
    words: tuple[str, ...] = ()
    not_with: tuple[str, ...] = ()
    facets: tuple[str, ...] = ()    # facets that mean something for it (and its children)
    trades: tuple[str, ...] = ()    # professions (categories only)
    kinds: tuple[str, ...] = ()     # kinds of business (categories only)
    read: bool = True               # False: only chosen by a person, never read off a page
    group: str = ''                 # expertise: hair, skin, nails, brows
    includes: tuple[str, ...] = ()  # services a line of this one comes with (a haircut is styled): not a combination
    was: dict[str, tuple[str, ...]] = field(default_factory=dict)
    code: str = ''                  # OBS code (codes.yaml): '01.04.06'; '' for expertise, occasions, facts
    usual: dict[str, str] = field(default_factory=dict)   # a facet's value it has unless said (a facial: area face)

    @property
    def category(self) -> str:
        return self.key.split('.', 1)[0]


@dataclass(frozen=True)
class Facet:
    key: str
    label: str
    default: str
    values: dict[str, str]          # value -> label
    words: dict[str, tuple[str, ...]]


@dataclass
class Taxonomy:
    terms: dict[str, Term]
    facets: dict[str, Facet]
    out_of_scope: tuple[str, ...]
    context_words: frozenset[str]
    says_nothing: tuple[str, ...]
    by_slug: dict[str, str] = field(default_factory=dict)
    by_was: dict[tuple[str, str], tuple[str, ...]] = field(default_factory=dict)
    children: dict[Optional[str], list[str]] = field(default_factory=dict)
    # phrase (tokens) -> keys, for services; for facets "facet:value"; for people terms
    _service_words: dict[tuple[str, ...], list[str]] = field(default_factory=dict)
    _facet_words: dict[tuple[str, ...], list[str]] = field(default_factory=dict)
    _people_words: dict[tuple[str, ...], list[str]] = field(default_factory=dict)
    _scope: set[tuple[str, ...]] = field(default_factory=set)

    # -- the tree --
    def get(self, key: Optional[str]) -> Optional[Term]:
        return self.terms.get(key) if key else None

    def ancestors(self, key: str) -> list[str]:
        """The term's parents, nearest first (hair.color.balayage: hair.color, hair)."""
        out, term = [], self.terms.get(key)
        while term is not None and term.parent:
            out.append(term.parent)
            term = self.terms.get(term.parent)
        return out

    def lineage(self, key: str) -> list[str]:
        """Itself, then its parents."""
        return [key] + self.ancestors(key)

    def descendants(self, key: str) -> list[str]:
        out, todo = [], list(self.children.get(key, []))
        while todo:
            k = todo.pop(0)
            out.append(k)
            todo.extend(self.children.get(k, []))
        return out

    def is_under(self, key: str, ancestor: str) -> bool:
        return ancestor in self.lineage(key)

    def service_of(self, key: str) -> str:
        """The service a technique belongs to (itself for a service; None-safe for categories)."""
        for k in self.lineage(key):
            if self.terms[k].kind == 'service':
                return k
        return key

    def facets_for(self, key: str) -> set[str]:
        """Facets that mean something for a term: its own and its parents'."""
        return {f for k in self.lineage(key) for f in self.terms[k].facets}

    def categories(self) -> list[Term]:
        return [self.terms[k] for k in self.children.get(None, [])]

    def for_old(self, kind: str, name: str) -> tuple[str, ...]:
        """Where an old term went: ('spec', 'Balayage') -> ('hair.color.balayage',)."""
        return self.by_was.get((kind, name), ())

    # -- finding words --
    def scope_out(self, text: str, covered: Iterable[tuple[int, int]] = ()) -> bool:
        """A word outside OBS (surgery, medicine...) in the text, other than inside a service's own phrase
        (`covered`: token spans): "Tattoo Removal" and "Lymphatic Drainage Massage" are services."""
        toks, spans = tokens(text), list(covered)
        return any(toks[i:i + n] in self._scope and not any(s <= i and i + n <= e for s, e in spans)
                   for n in range(1, MAX_WORDS + 1) for i in range(len(toks)))

    def find(self, text: str, which: str = 'services') -> list[Match]:
        """Every phrase of the files in a text, as (keys, start, end), longest first and not overlapping."""
        table = {'services': self._service_words, 'facets': self._facet_words, 'people': self._people_words}[which]
        return _find(tokens(text), table)


@dataclass(frozen=True)
class Match:
    keys: tuple[str, ...]
    start: int
    end: int
    words: str

    @property
    def size(self) -> int:
        return self.end - self.start


def _find(toks: tuple[str, ...], table: dict[tuple[str, ...], list[str]]) -> list[Match]:
    found: list[Match] = []
    for i in range(len(toks)):
        for n in range(min(MAX_WORDS, len(toks) - i), 0, -1):
            keys = table.get(toks[i:i + n])
            if keys:
                found.append(Match(tuple(keys), i, i + n, ' '.join(toks[i:i + n])))
    found.sort(key=lambda m: (-m.size, m.start))
    taken: list[Match] = []
    for m in found:
        if not any(m.start < t.end and t.start < m.end for t in taken):
            taken.append(m)
    return sorted(taken, key=lambda m: m.start)


def _add(table: dict[tuple[str, ...], list[str]], phrase: str, key: str) -> None:
    toks = tokens(phrase)
    if toks and key not in table.setdefault(toks, []):
        table[toks].append(key)


def load(directory: str | Path) -> Taxonomy:
    d = Path(directory)
    services = yaml.safe_load((d / 'services.yaml').read_text())
    facets = yaml.safe_load((d / 'facets.yaml').read_text())
    people = yaml.safe_load((d / 'people.yaml').read_text())
    scope = yaml.safe_load((d / 'scope.yaml').read_text())
    terms: dict[str, Term] = {}

    def was_of(row: dict[str, Any]) -> dict[str, tuple[str, ...]]:
        return {k: tuple(v) for k, v in (row.get('was') or {}).items()}

    def walk(rows: list[dict[str, Any]], parent: Optional[str], depth: int) -> None:
        for row in rows:
            kind = ('category', 'service', 'technique')[min(depth, 2)]
            terms[row['key']] = Term(
                key=row['key'], kind=kind, label=row['label'], slug=row['slug'], parent=parent,
                words=tuple(row.get('words') or ()), not_with=tuple(row.get('not_with') or ()),
                facets=tuple(row.get('facets') or ()), trades=tuple(row.get('trades') or ()),
                kinds=tuple(row.get('kinds') or ()), read=row.get('read', True), was=was_of(row),
                includes=tuple(row.get('includes') or ()), usual=dict(row.get('usual') or {}))
            walk(row.get('children') or [], row['key'], depth + 1)

    walk(services, None, 0)
    # OBS Codes (obs/scripts/codes.py): one permanent numeric code per service concept, append-only
    if (d / 'codes.yaml').exists():
        for row in (yaml.safe_load((d / 'codes.yaml').read_text()) or {}).get('codes') or []:
            if row.get('status', 'active') == 'active' and row.get('key') in terms:
                terms[row['key']] = replace(terms[row['key']], code=str(row['code']))
    for section, kind in (('expertise', 'expertise'), ('occasions', 'occasion'), ('salon_facts', 'fact')):
        for row in people.get(section) or []:
            terms[row['key']] = Term(key=row['key'], kind=kind, label=row['label'],
                                     slug=row.get('slug') or row['key'].split('.', 1)[1].replace('.', '-').replace('_', '-'),
                                     words=tuple(row.get('words') or ()), group=row.get('group', ''), was=was_of(row))
    tax = Taxonomy(
        terms=terms,
        facets={k: Facet(key=k, label=v['label'], default=v['default'],
                         values={vk: (vv or {}).get('label', '') for vk, vv in v['values'].items()},
                         words={vk: tuple((vv or {}).get('words') or ()) for vk, vv in v['values'].items()})
                for k, v in facets.items()},
        out_of_scope=tuple(scope.get('out_of_scope') or ()),
        context_words=frozenset(tokens(' '.join(scope.get('context_words') or ()))),
        says_nothing=tuple(scope.get('says_nothing') or ()))
    for t in terms.values():
        tax.children.setdefault(t.parent, []).append(t.key) if t.kind in ('category', 'service', 'technique') else None
        if t.kind in ('category', 'service', 'technique'):
            tax.by_slug[t.slug] = t.key
        for kind_, names in t.was.items():
            for name in names:
                tax.by_was[(kind_, name)] = tax.by_was.get((kind_, name), ()) + (t.key,)
        table = tax._service_words if t.kind in ('category', 'service', 'technique') else tax._people_words
        if t.read or t.kind not in ('category', 'service', 'technique'):
            for w in t.words:
                _add(table, w, t.key)
    for f in tax.facets.values():
        for value, words in f.words.items():
            for w in words:
                _add(tax._facet_words, w, f'{f.key}:{value}')
    tax._scope = {tokens(w) for w in tax.out_of_scope if tokens(w)}
    return tax


@lru_cache(maxsize=2)
def _cached(directory: str) -> Taxonomy:
    return load(directory)


def taxonomy() -> Taxonomy:
    """The taxonomy of this app (REFERENCE_DIR/taxonomy), loaded once per process."""
    try:
        from flask import current_app
        base = current_app.config.get('REFERENCE_DIR') or 'reference'
    except RuntimeError:                      # outside the app: scripts, the evaluation
        base = 'reference'
    return _cached(str(Path(base) / 'taxonomy'))


# ---- Reading a menu line ----

@dataclass
class LineClass:
    """What a menu line is, in the taxonomy's terms, with the words that said so."""
    services: list[str] = field(default_factory=list)     # deepest terms found (a technique, else a service)
    line: str = 'service'
    visit: str = 'full'
    audience: str = 'any'
    client: str = 'any'
    extent: str = 'unstated'
    length: str = 'unstated'
    area: str = 'unstated'
    level: str = 'unstated'
    basis: str = 'fixed'
    out_of_scope: bool = False
    via: Optional[str] = None       # name | section | business: where the service came from
    evidence: list[str] = field(default_factory=list)    # the words, as normalised

    @property
    def service(self) -> Optional[str]:
        """The one service this line is (None for none, or for a combination)."""
        return self.services[0] if len(self.services) == 1 else None

    @property
    def comparable(self) -> bool:
        """One visit's price for one service, for anyone or women, by a set price: can be compared."""
        return (self.service is not None and self.line == 'service' and not self.out_of_scope
                and self.area != 'multiple'
                and self.basis in COMPARABLE_BASIS and self.audience in ('any', 'women')
                and self.level in COMPARABLE_LEVEL and self.client != 'new')

    def codes(self, tax: Optional[Taxonomy] = None) -> list[str]:
        """The OBS codes of this line's services, in the same order as `services`."""
        tax = tax or taxonomy()
        return [tax.terms[k].code for k in self.services]

    def price_key(self, tax: Optional[Taxonomy] = None) -> Optional[tuple[str, ...]]:
        """What this line's price is compared with: the same service, and the same of each facet that
        means something for it (a full highlight with full highlights, a lash fill with lash fills)."""
        if not self.comparable or self.service is None:
            return None
        tax = tax or taxonomy()
        if tax.terms[self.service].kind == 'category':
            return None                 # "Chin" with no heading: hair removal, but waxing or threading?
        means = tax.facets_for(self.service)
        key = [self.service]
        for f in ('visit', 'extent', 'length', 'area'):
            if f in means:
                key.append(f'{f}:{getattr(self, f)}')
        return tuple(key)


_KIND_BASIS = {'fixed': 'fixed', 'from': 'from', 'range': 'range', 'per_unit': 'per_unit', 'free': 'free',
               'consult': 'on_request', 'hourly': 'hourly'}


def _category_of(tax: Taxonomy, keys: Iterable[str]) -> set[str]:
    return {tax.terms[k].category for k in keys}


def _deepest(tax: Taxonomy, keys: Iterable[str]) -> list[str]:
    """Drop a term whose descendant is also there (highlights and hair color: highlights)."""
    keys = list(dict.fromkeys(keys))
    return [k for k in keys if not any(o != k and tax.is_under(o, k) for o in keys)]


def _without_included(tax: Taxonomy, keys: list[str]) -> list[str]:
    """Drop a service another one on the line comes with ("Shampoo, Cut & Blowdry" is a haircut)."""
    def includes(a: str, b: str) -> bool:
        return any(tax.is_under(b, inc) for k in tax.lineage(a) for inc in tax.terms[k].includes)
    return [b for b in keys if not any(a != b and includes(a, b) for a in keys)]


_INCLUDED = re.compile(r'\((?:includes?|incudes|including|incl\.?|comes with)\b[^)]*\)', re.I)


def _read_in(tax: Taxonomy, words: str, cat: str, section: Optional[str] = None) -> list[str]:
    """Words read inside one category: with its name before them ("Tint" in Brows: brow tint), else beside
    the section's. Only a phrase that takes in one of the words counts, never the name's alone ("Lashes")."""
    said = tokens(words)
    for before, after in ((tax.terms[cat].label, ''), ('', section or ''), (section or '', '')):
        pre = tokens(before)
        toks = pre + said + tokens(after)
        lo, hi = len(pre), len(pre) + len(said)
        keys = [k for m in _find(toks, tax._service_words) if m.end > lo and m.start < hi
                for k in m.keys if tax.terms[k].category == cat and k != cat]
        if keys:
            return _deepest(tax, keys)
    return []


def _services(tax: Taxonomy, text: str) -> tuple[list[str], list[Match]]:
    toks = tokens(text)
    matches = _find(toks, tax._service_words)
    keys: list[str] = []
    kept: list[Match] = []
    for m in matches:
        for k in m.keys:
            lineage_not = [w for a in tax.lineage(k) for w in tax.terms[a].not_with]
            if lineage_not and _find(toks, {tokens(w): ['x'] for w in lineage_not}):
                continue
            keys.append(k)
            kept.append(m)
    return _deepest(tax, keys), kept


_DASH = re.compile(r'\s[-\u2013\u2014]\s|[\u2013\u2014]')


def _without_name_words(tax: Taxonomy, text: str, keys: list[str],
                        matches: list[Match]) -> tuple[list[str], list[Match]]:
    """A line named before a dash and described after it ("The Blonde Reset — Full Foil, Long Hair"): when the
    description names a service and the name is mostly other words, a service word in the name is part of the
    name, not a second service (OBS-1). A name that is all service ("Balayage — Toner") keeps its service."""
    parts = _DASH.split(text, maxsplit=1)
    if len(parts) < 2:
        return keys, matches
    before, after = parts
    after_keys = _services(tax, after)[0]
    before_keys, before_matches = _services(tax, before)
    if not after_keys or not before_keys:
        return keys, matches
    covered = {i for m in before_matches for i in range(m.start, m.end)}
    if len(covered) * 2 >= len(tokens(before)):
        return keys, matches
    # only a word for the same service as the description's ("Blonde" beside highlights: both hair color), never
    # another service ("Tox & Peel Membership - ... Peel", "Updo - No Braids") or a word that needs context ("Classic")
    if all(m.size == 1 and m.words in tax.context_words for m in _services(tax, after)[1]):
        return keys, matches
    services_after = {tax.service_of(a) for a in after_keys}
    drop = {k for k in before_keys if k not in after_keys and tax.service_of(k) in services_after
            and not any(tax.is_under(a, k) or tax.is_under(k, a) for a in after_keys)}
    if not drop:
        return keys, matches
    n = len(tokens(before))
    return ([k for k in keys if k not in drop],
            [m for m in matches if not (m.end <= n and set(m.keys) <= drop)])


def classify_line(name: str, section: Optional[str] = None, description: Optional[str] = None,
                  kind: Optional[str] = None, price_type: Optional[str] = None,
                  price_unit: Optional[str] = None, tax: Optional[Taxonomy] = None) -> LineClass:
    """One menu line in the taxonomy's terms.

    name: as the menu writes it ("Full Highlight - Long Hair"); section: the menu's heading over it
    ("Color Services"); kind: the business's kind or the professional's profession (nail_salon, hair);
    price_type / price_unit: as read (fixed, from, range, per_unit, consult, free; "unit").
    The service comes from the name; else from the section; a word that needs context ("Tint", "Fill",
    "Classic") takes the section's category, else the business's. A line that names an area only
    ("Chin", "Full Legs") takes its section's service.
    """
    tax = tax or taxonomy()
    out = LineClass()
    text = str(name or '')
    alone = _INCLUDED.sub(' ', text)           # "InfraGlow Facial (includes dermaplane)" is a facial
    if alone != text and _services(tax, alone)[0]:
        text = alone
    service_keys, service_matches = _services(tax, text)
    service_keys, service_matches = _without_name_words(tax, text, service_keys, service_matches)
    service_spans = [(m.start, m.end) for m in service_matches]
    # Outside OBS (spec 1: surgery, medicine...), never a market's choice: REVELLE's is app/models/scope.py's
    if tax.scope_out(text, service_spans) or (
            section and not service_keys
            and tax.scope_out(section, [(m.start, m.end) for m in _services(tax, section)[1]])):
        out.out_of_scope = True

    # Facets, from the name (a section can say a kind of line: "Add-ons", "Packages", "Kids")
    toks = tokens(text)
    facet_hits = _find(toks, tax._facet_words)
    last_area = 0
    for m in facet_hits:
        inside = any(s <= m.start and m.end <= e for s, e in service_spans)
        for fv in m.keys:
            f, v = fv.split(':', 1)
            if inside and (f not in ('audience', 'level', 'line') and
                           not any(f in tax.facets_for(k) for k in service_keys)):
                continue            # "brazilian" in "Brazilian Blowout", "touch up" in "Root Touch-Up"
            current = getattr(out, f)
            if f == 'audience' and {current, v} == {'men', 'women'}:
                out.audience = 'any'          # "Mens/Womens Clipper Cut"
                continue
            if current == tax.facets[f].default:
                setattr(out, f, v)
                out.evidence.append(f'{f}:{m.words}')
            elif (f == 'area' and v != current and 'multiple' in tax.facets['area'].values
                  and 'or' not in toks[last_area:m.start]):
                out.area = 'multiple'             # "Face + Neck", "Bikini & Underarm": never one area's price
                out.evidence.append(f'{f}:{m.words}')   # ("Lip or Chin" is one area, the client's choice)
            if f == 'area':
                last_area = m.end
    if section:
        for m in _find(tokens(section), tax._facet_words):
            for fv in m.keys:
                f, v = fv.split(':', 1)
                if f in ('line', 'audience') and getattr(out, f) == tax.facets[f].default and v != 'consultation':
                    setattr(out, f, v)
                    out.evidence.append(f'section {f}:{m.words}')
    if price_type in _KIND_BASIS and price_type != 'fixed':
        out.basis = _KIND_BASIS[price_type]
    elif price_unit and _find(tokens(price_unit), tax._facet_words):
        for m in _find(tokens(price_unit), tax._facet_words):
            for fv in m.keys:
                if fv.startswith('basis:'):
                    out.basis = fv.split(':', 1)[1]

    # The service
    section_keys = _services(tax, section)[0] if section else []
    section_cats = _category_of(tax, section_keys)
    kind_cats = {t.category for t in tax.categories() if kind and (kind in t.kinds or kind in t.trades)}
    context = section_cats or kind_cats
    # A single word that needs context ("Tint", "Fill", "Classic"), against a section that says otherwise
    weak = bool(service_keys) and all(m.size == 1 and m.words in tax.context_words for m in service_matches)

    if service_keys and not weak:
        # A word that needs context read beside the line's own services ("Brow Wax with Tint": a brow tint)
        # (a category's own word, "Hair" in "Ear Hair Waxing", says no category; a word read nowhere else stays)
        strong_cats = {tax.terms[k].category for m in service_matches
                       if not (m.size == 1 and m.words in tax.context_words) for k in m.keys
                       if tax.terms[k].kind != 'category'}
        for m in service_matches:
            off = [k for k in m.keys if m.size == 1 and m.words in tax.context_words
                   and tax.terms[k].category not in strong_cats]
            again = [k for cat in strong_cats for k in _read_in(tax, m.words, cat)] if off else []
            if again:
                service_keys = [k for k in service_keys if k not in off] + again
        # ...and one no phrase took, right after "with", "and" or "+" ("Brow Wax with Tint", "Wax & Tint")
        taken = {i for m in service_matches for i in range(m.start, m.end)}
        for i, t in enumerate(toks):
            if t in tax.context_words and i not in taken and i and toks[i - 1] in ('with', 'and', 'plus'):
                for cat in strong_cats:
                    service_keys += _read_in(tax, t, cat)
    if service_keys and section_keys and weak:
        # "Tint" under Brows is a brow tint, "Fill" under Lashes a lash fill: the word read inside the
        # section's category (the line's own, when it names one: "Brow ... Wax + Tint" under Brow + Lash),
        # else the section's own service ("Classic" under Pedicures). Several such words are read one by one.
        cats = ({tax.terms[k].category for k in service_keys} & section_cats) or section_cats
        weak_words = list(dict.fromkeys(t for t in toks if t in tax.context_words))
        service_keys = []
        for cat in cats:
            each = [k for w in weak_words for k in _read_in(tax, w, cat)] if len(weak_words) > 1 else []
            service_keys += each or _read_in(tax, text, cat, section)
    elif service_keys and context and len(_category_of(tax, service_keys)) > 1:
        in_context = [k for k in service_keys if tax.terms[k].category in context]
        service_keys = in_context or service_keys
    # One phrase that could be either of two services ("Soak Off": a manicure's or the enhancements'), under
    # a section that names one of them ("Enhancements"): that one (OBS-34)
    if section_keys and len(service_keys) > 1:
        for m in service_matches:
            if len(m.keys) > 1:
                agree = [k for k in m.keys if any(k == s or tax.is_under(k, s) or tax.is_under(s, k)
                                                  for s in section_keys)]
                if agree:
                    service_keys = [k for k in service_keys if k not in m.keys or k in agree]
    # A section that says more of the same service ("Lower Body" under Laser Hair Removal)
    service_keys = [next((s for s in section_keys if s != k and tax.is_under(s, k)), k) for k in service_keys]
    if service_keys:
        out.via = 'name'
    if not service_keys and section_keys:
        service_keys = section_keys if len(section_keys) == 1 else []
        out.via = 'section' if service_keys else None
    if not service_keys and out.area != 'unstated' and not section_keys:
        # "Chin", "Full Legs" with no section that says otherwise: waxing, unless an injector's or a med spa's
        if 'injectables' not in kind_cats:          # (a category: waxing is the commonest line with one)
            service_keys = ['hair_removal']
            out.via = 'business'
    if service_keys and out.area == 'brows' and any(tax.is_under(k, 'hair_removal') for k in service_keys):
        service_keys = ['brows.shaping.wax' if any(tax.is_under(k, 'hair_removal.wax') or k == 'hair_removal'
                                                  for k in service_keys) else 'brows.shaping']
    out.services = _without_included(tax, _deepest(tax, service_keys))
    # An area only for services that have one: "Back to Roots" and "Middle of Back" say no area of a root
    # touch-up or a colour (OBS-2). Several areas named ("Brow & Lip Wax", "Face, Neck & Chest") stay
    # 'multiple': never one service's price.
    if (out.services and out.area not in ('unstated', 'multiple')
            and not any('area' in tax.facets_for(k) for k in out.services)):
        out.area = 'unstated'
        out.evidence = [e for e in out.evidence if not e.startswith('area:')]
    # A facet's usual value says nothing ("Face Firming Facial" is a facial, as "Back Facial" isn't) (OBS-36)
    for f in ('area',):
        val = getattr(out, f)
        if out.services and val != tax.facets[f].default and all(
                any(tax.terms[a].usual.get(f) == val for a in tax.lineage(k)) for k in out.services):
            setattr(out, f, tax.facets[f].default)
            out.evidence = [e for e in out.evidence if not e.startswith(f'{f}:')]
    out.evidence += [m.words for m in service_matches if m.keys and set(m.keys) & set(out.services)] or (
        [f'section:{section}'] if out.via == 'section' else [])
    if len(out.services) > 1 and out.line == 'service':
        out.line = 'combo'
    return out
