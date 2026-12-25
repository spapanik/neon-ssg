from __future__ import annotations

import os
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Final, TypeVar, cast
from urllib.parse import urlsplit

from dj_settings import UNDEFINED, ConfigParser, Sentinel
from dj_settings.lib.exceptions import SettingNotFoundError

from neon_ssg.lib.coercers import as_bool, as_str
from neon_ssg.lib.diagnostics import DiagnosticCode, DiagnosticCollector, diagnostic
from neon_ssg.lib.loader import ENV_NAMESPACE, ConfigSource
from neon_ssg.lib.locales import labels
from neon_ssg.lib.validators import absolute_url, non_empty, one_of, within_root

if TYPE_CHECKING:
    from collections.abc import Callable

T = TypeVar("T")

_REPO_SCALAR_PATHS: Final[frozenset[str]] = frozenset(
    {"repo.url", "repo.name", "repo.provider", "repo.branch", "repo.edit_path"}
)

DEFAULT_MARKDOWN_EXTENSIONS: Final[tuple[str, ...]] = (
    "admonition",
    "pymdownx.details",
    "pymdownx.superfences",
    "pymdownx.highlight",
    "pymdownx.inlinehilite",
    "pymdownx.tabbed",
    "pymdownx.tasklist",
    "pymdownx.snippets",
    "pymdownx.smartsymbols",
    "attr_list",
    "def_list",
    "md_in_html",
    "footnotes",
    "tables",
    "abbr",
    "toc",
    "meta",
)

DEFAULT_THEME_FEATURES: Final[frozenset[str]] = frozenset(
    {"search", "code.copy", "nav.index_pages"}
)
SUPPORTED_THEME_FEATURES: Final[frozenset[str]] = DEFAULT_THEME_FEATURES | {
    "code.annotate",
    "nav.instant",
    "nav.instant_progress",
    "search.suggest",
    "search.share",
    "nav.breadcrumbs",
    "nav.back_to_top",
    "nav.tracking",
    "toc.follow",
    "content.tooltips",
}

_SUPPORTED_KEYS: Final = {
    "site": frozenset({"name", "description", "author", "copyright", "url"}),
    "content": frozenset(
        {
            "docs_root",
            "site_root",
            "not_found",
            "assets",
            "remove_prefix",
            "remove_suffix",
            "casefold_urls",
            "non_ascii_urls",
            "include",
            "nav",
        }
    ),
    "repo": frozenset({"url", "name", "provider", "branch", "edit_path"}),
    "theme": frozenset(
        {"name", "logo", "favicon", "text", "code", "features", "icons"}
    ),
    "markdown": frozenset({"mermaid"}),
    "i18n": frozenset({"default", "locales", "fallback"}),
    "translations": frozenset({"default", "alternate"}),
    "blog": frozenset({"page_size"}),
}


def check_supported_settings(
    source: ConfigSource, collector: DiagnosticCollector
) -> None:
    for section, value in source.parser.data.items():
        if section == "plugins":
            # Module names and their options are validated during resolution.
            continue
        if section not in _SUPPORTED_KEYS:
            unsupported = [str(section)]
        elif isinstance(value, Mapping):
            unsupported = [
                f"{section}.{key}"
                for key in value
                if key not in _SUPPORTED_KEYS[section]
            ]
        else:
            collector.add(
                diagnostic(
                    DiagnosticCode.INVALID_CONFIG_VALUE,
                    f"'{section}' must be a mapping",
                    source=source.stem,
                )
            )
            continue
        for path in unsupported:
            collector.add(
                diagnostic(
                    DiagnosticCode.UNKNOWN_CONFIG_KEY,
                    f"'{path}' is not supported by the builder",
                    source=source.stem,
                    hint="Remove the setting or consult the usage documentation.",
                )
            )
    theme = source.parser.data.get("theme", {})
    if isinstance(theme, Mapping):
        if theme.get("name", "neon") != "neon":
            collector.add(
                diagnostic(
                    DiagnosticCode.UNKNOWN_CONFIG_KEY,
                    "Only the neon theme is supported",
                    source=source.stem,
                )
            )
        for feature in (
            theme.get("features", [])
            if isinstance(theme.get("features", []), list)
            else []
        ):
            if isinstance(feature, str) and feature not in SUPPORTED_THEME_FEATURES:
                collector.add(
                    diagnostic(
                        DiagnosticCode.UNKNOWN_CONFIG_KEY,
                        f"theme.features: '{feature}' is not supported",
                        source=source.stem,
                    )
                )


def _theme_features(
    source: ConfigSource, collector: DiagnosticCollector
) -> frozenset[str]:
    theme = source.parser.data.get("theme", {})
    features = theme.get("features") if isinstance(theme, Mapping) else None
    if features is None:
        return DEFAULT_THEME_FEATURES
    if not isinstance(features, list) or not all(
        isinstance(feature, str) for feature in features
    ):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE,
                "'theme.features' must be a list of strings",
                source=source.stem,
            )
        )
        return DEFAULT_THEME_FEATURES
    enabled = set(features)
    if "nav.instant_progress" in enabled:
        enabled.add("nav.instant")
    if enabled & {"search.suggest", "search.share"}:
        enabled.add("search")
    return frozenset(enabled)


def _theme_icons(
    source: ConfigSource, collector: DiagnosticCollector, resolver: _ScalarResolver
) -> dict[str, str]:
    theme = source.parser.data.get("theme", {})
    icons = theme.get("icons", {}) if isinstance(theme, Mapping) else {}
    if not isinstance(icons, Mapping):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE,
                "'theme.icons' must be a mapping",
                source=source.stem,
            )
        )
        return {}
    for name in icons:
        if name != "repo":
            collector.add(
                diagnostic(
                    DiagnosticCode.UNKNOWN_CONFIG_KEY,
                    f"theme.icons: unsupported icon {name!r}",
                    source=source.stem,
                )
            )
    repo_icon = resolver.optional(
        "theme.icons.repo", rtype=as_str, validator=one_of("github")
    )
    return {} if repo_icon is None else {"repo": repo_icon}


@dataclass(frozen=True, slots=True)
class SiteConfig:
    name: str
    description: str | None
    url: str | None
    author: str | None
    copyright: str | None


@dataclass(frozen=True, slots=True)
class IncludeEntry:
    src: Path
    target: PurePosixPath


@dataclass(frozen=True, slots=True)
class NavEntry:
    title: str | None
    target: PurePosixPath | None
    children: tuple[NavEntry, ...]


@dataclass(frozen=True, slots=True)
class ContentConfig:
    docs_root: Path
    site_root: Path
    include: tuple[IncludeEntry, ...]
    nav: tuple[NavEntry, ...] | None
    exclude: tuple[str, ...]
    not_found: PurePosixPath
    remove_prefix: str | None = None
    remove_suffix: str | None = None
    assets: str = "assets"
    casefold_urls: bool = True
    non_ascii_urls: str = "warn"


@dataclass(frozen=True, slots=True)
class RepoConfig:
    url: str
    name: str
    provider: str | None
    branch: str
    edit_path: PurePosixPath | None


@dataclass(frozen=True, slots=True)
class ThemeConfig:
    name: str
    overrides: Path | None
    features: frozenset[str]
    palette: Mapping[str, str]
    icons: Mapping[str, str]
    logo: PurePosixPath | None
    favicon: PurePosixPath | None
    text: str = "Roboto"
    code: str = "Roboto Mono"


@dataclass(frozen=True, slots=True)
class MarkdownConfig:
    extensions: tuple[str, ...]
    extension_config: Mapping[str, Mapping[str, object]]
    mermaid: bool = False


@dataclass(frozen=True, slots=True)
class LocaleConfig:
    code: str
    name: str
    flag: str | None
    docs_dir: Path
    nav: Path | None


@dataclass(frozen=True, slots=True)
class I18nConfig:
    default: str
    fallback: bool
    locales: tuple[LocaleConfig, ...]


@dataclass(frozen=True, slots=True)
class DefaultTranslation:
    name: str
    link: PurePosixPath
    path: PurePosixPath
    lang: str
    nav: list[object] | None = None
    ui: Mapping[str, str] | None = None


@dataclass(frozen=True, slots=True)
class BlogConfig:
    page_size: int


@dataclass(frozen=True, slots=True)
class VersionsConfig:
    provider: str
    branch: str
    default: str | None


@dataclass(frozen=True, slots=True)
class AssetsConfig:
    offline: bool
    vendor_dir: PurePosixPath


@dataclass(frozen=True, slots=True)
class Config:
    site: SiteConfig
    content: ContentConfig
    repo: RepoConfig | None
    theme: ThemeConfig
    markdown: MarkdownConfig
    i18n: I18nConfig
    versions: VersionsConfig
    assets: AssetsConfig
    plugins: tuple[str, ...]
    """Enabled module names in configuration order."""

    config_stem: Path
    resolution_root: Path
    default_translation: DefaultTranslation | None = None
    alternate_translations: tuple[DefaultTranslation, ...] = ()
    blog: BlogConfig | None = None


class _ScalarResolver:
    __slots__ = ("cli_values", "collector", "failed", "parser")

    def __init__(
        self,
        parser: ConfigParser,
        collector: DiagnosticCollector,
        cli_values: Mapping[str, object],
    ) -> None:
        self.parser = parser
        self.collector = collector
        self.cli_values = cli_values
        self.failed: set[str] = set()

    def _cli_value(self, path: str) -> object:
        return self.cli_values.get(path, UNDEFINED)

    def _record(self, path: str, exc: Exception) -> None:
        self.failed.add(path)
        if isinstance(exc, SettingNotFoundError):
            message = f"'{path}' is required"
            hint = "\n".join(exc.__notes__)
        else:
            message = f"'{path}' {exc}"
            hint = None

        self.collector.add(
            diagnostic(DiagnosticCode.INVALID_CONFIG_VALUE, message, hint=hint)
        )

    def setting(
        self,
        path: str,
        *,
        rtype: Callable[[object], T],
        default: T,
        validator: Callable[[object], None] | None = None,
    ) -> T:
        sections, name = _setting_path(path)
        cli_value = cast("T | Sentinel", self._cli_value(path))
        try:
            return self.parser.get_setting(
                name,
                cli_value=cli_value,
                sections=sections,
                env_namespace=ENV_NAMESPACE,
                rtype=rtype,
                default=default,
                validator=validator,
            )
        except (SettingNotFoundError, TypeError, ValueError) as exc:
            self._record(path, exc)
            return default

    def optional(
        self,
        path: str,
        *,
        rtype: Callable[[object], T],
        default: T | None = None,
        validator: Callable[[object], None] | None = None,
    ) -> T | None:
        sections, name = _setting_path(path)
        cli_value = cast("T | Sentinel", self._cli_value(path))
        try:
            # dj_settings deliberately returns defaults without coercing them.
            # Casting here expresses its supported nullable-default behaviour.
            return self.parser.get_setting(
                name,
                cli_value=cli_value,
                sections=sections,
                env_namespace=ENV_NAMESPACE,
                rtype=rtype,
                default=cast("T", default),
                validator=validator,
            )
        except (SettingNotFoundError, TypeError, ValueError) as exc:
            self._record(path, exc)
            return default

    def required(
        self,
        path: str,
        *,
        rtype: Callable[[object], T],
        validator: Callable[[object], None] | None = None,
    ) -> T | None:
        sections, name = _setting_path(path)
        cli_value = cast("T | Sentinel", self._cli_value(path))
        try:
            return self.parser.get_setting(
                name,
                cli_value=cli_value,
                sections=sections,
                env_namespace=ENV_NAMESPACE,
                rtype=rtype,
                validator=validator,
            )
        except (SettingNotFoundError, TypeError, ValueError) as exc:
            self._record(path, exc)
            return None


def _setting_path(path: str) -> tuple[tuple[str, ...], str]:
    *sections, name = path.split(".")
    return tuple(sections), name


def _resolved_path(root: Path, value: str | None) -> Path | None:
    return None if value is None else (root / value).resolve()


def _repo_name(url: str | None) -> str:
    if url is None:
        return ""

    return urlsplit(url).path.rstrip("/").rsplit("/", maxsplit=1)[-1]


def _repo_provider(url: str | None) -> str | None:
    if url is None:
        return None

    providers = {
        "bitbucket.org": "bitbucket",
        "codeberg.org": "codeberg",
        "github.com": "github",
        "gitlab.com": "gitlab",
    }
    return providers.get(urlsplit(url).hostname or "")


def _repo_is_present(parser: ConfigParser, cli_values: Mapping[str, object]) -> bool:
    file_section = "repo" in parser.data
    environment = any(
        f"{ENV_NAMESPACE}__{path.replace('.', '__').upper()}" in os.environ
        for path in _REPO_SCALAR_PATHS
    )
    cli = any(
        path in _REPO_SCALAR_PATHS and not isinstance(value, Sentinel)
        for path, value in cli_values.items()
    )
    return file_section or environment or cli


def _locale_codes(parser: ConfigParser) -> tuple[str, ...]:
    i18n = parser.data.get("i18n")
    if not isinstance(i18n, Mapping):
        return ("en",)

    locales = i18n.get("locales")
    if not isinstance(locales, Mapping):
        return ("en",)

    codes = tuple(code for code in locales if isinstance(code, str))
    return codes or ("en",)


def _site_url(value: object) -> None:
    absolute_url(value)
    parts = urlsplit(as_str(value))
    if parts.scheme not in {"http", "https"} or parts.query or parts.fragment:
        msg = "must be an HTTP(S) base URL without a query or fragment"
        raise ValueError(msg)


def _asset_directory(value: object) -> None:
    name = as_str(value)
    if not name or name.startswith(".") or "/" in name or "\\" in name or ":" in name:
        msg = "must be a single, non-hidden directory name"
        raise ValueError(msg)


def _image_path(value: object) -> None:
    name = as_str(value)
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or not path.parts
        or ".." in path.parts
        or "\\" in name
        or ":" in name
    ):
        msg = "must be a relative file path within the assets img directory"
        raise ValueError(msg)


def _regex(value: object) -> None:
    try:
        re.compile(as_str(value))
    except re.error as exc:
        msg = f"must be a valid regular expression: {exc}"
        raise ValueError(msg) from exc


def _language_tag(value: object) -> None:
    if not re.fullmatch(r"[a-zA-Z]{2,8}(?:-[a-zA-Z0-9]{1,8})*", as_str(value)):
        msg = "must be a language tag such as en-GB"
        raise ValueError(msg)


def _translation_entry(
    entry: object, key: str, collector: DiagnosticCollector
) -> DefaultTranslation | None:
    if not isinstance(entry, Mapping):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE, f"'{key}' must be a mapping"
            )
        )
        return None
    values: dict[str, str] = {}
    fields = ("name", "link", "lang", "path")
    for field in fields:
        value = entry.get(field, entry.get("link") if field == "path" else None)
        if not isinstance(value, str) or not value.strip():
            collector.add(
                diagnostic(
                    DiagnosticCode.INVALID_CONFIG_VALUE,
                    f"'{key}.{field}' must be a non-empty string",
                )
            )
            continue
        path = PurePosixPath(value)
        if field in {"link", "path"} and (
            path.is_absolute()
            or not path.parts
            or "\\" in value
            or ":" in value
            or any(part.startswith(".") for part in path.parts)
        ):
            collector.add(
                diagnostic(
                    DiagnosticCode.INVALID_CONFIG_VALUE,
                    f"'{key}.{field}' must be a safe relative path",
                )
            )
            continue
        if field == "lang":
            try:
                _language_tag(value)
            except ValueError as exc:
                collector.add(
                    diagnostic(
                        DiagnosticCode.INVALID_CONFIG_VALUE, f"'{key}.lang' {exc}"
                    )
                )
                continue
        values[field] = value
    nav = entry.get("nav")
    if nav is not None and not isinstance(nav, list):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE, f"'{key}.nav' must be a list"
            )
        )
        return None
    ui = entry.get("ui", {})
    if not isinstance(ui, Mapping) or not all(
        isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in ui.items()
    ):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE,
                f"'{key}.ui' must map labels to non-empty strings",
            )
        )
        return None
    if len(values) != len(fields):
        return None
    for label in sorted(ui.keys() - labels("en", None).keys()):
        collector.add(
            diagnostic(
                DiagnosticCode.UNKNOWN_CONFIG_KEY,
                f"'{key}.ui.{label}' is not a supported theme label",
            )
        )
    return DefaultTranslation(
        name=values["name"],
        link=PurePosixPath(values["link"]),
        path=PurePosixPath(values["path"]),
        lang=values["lang"],
        nav=nav,
        ui=dict(ui),
    )


def _translations(
    data: Mapping[str, object], collector: DiagnosticCollector
) -> tuple[DefaultTranslation | None, tuple[DefaultTranslation, ...]]:
    translations = data.get("translations")
    if translations is None:
        return None, ()
    if not isinstance(translations, Mapping):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE, "'translations' must be a mapping"
            )
        )
        return None, ()
    defaults = translations.get("default")
    default = None
    if (
        not isinstance(defaults, list)
        or len(defaults) != 1
        or not isinstance(defaults[0], Mapping)
    ):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE,
                "'translations.default' must contain exactly one entry",
            )
        )
    else:
        default = _translation_entry(defaults[0], "translations.default", collector)
    alternate = translations.get("alternate", [])
    if not isinstance(alternate, list):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE,
                "'translations.alternate' must be a list",
            )
        )
        return default, ()
    locales = [default] if default is not None else []
    others = []
    for index, entry in enumerate(alternate):
        key = f"translations.alternate[{index}]"
        locale = _translation_entry(entry, key, collector)
        if locale is None:
            continue
        for previous in locales:
            if locale.lang.casefold() == previous.lang.casefold():
                collector.add(
                    diagnostic(
                        DiagnosticCode.INVALID_CONFIG_VALUE,
                        f"'{key}.lang' duplicates {previous.lang}",
                    )
                )
            for field in ("path", "link"):
                left = PurePosixPath(
                    unicodedata.normalize("NFC", str(getattr(locale, field))).casefold()
                )
                right = PurePosixPath(
                    unicodedata.normalize(
                        "NFC", str(getattr(previous, field))
                    ).casefold()
                )
                if left.is_relative_to(right) or right.is_relative_to(left):
                    collector.add(
                        diagnostic(
                            DiagnosticCode.INVALID_CONFIG_VALUE,
                            f"'{key}.{field}' overlaps {right}",
                        )
                    )
        locales.append(locale)
        others.append(locale)
    return default, tuple(others)


def _plugins(source: ConfigSource, collector: DiagnosticCollector) -> tuple[str, ...]:
    entries = source.parser.data.get("plugins", {})
    if not isinstance(entries, Mapping):
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE,
                "'plugins' must be a mapping of Python modules to options",
                source=source.stem,
            )
        )
        return ()
    enabled = []
    for name, options in entries.items():
        if (
            not isinstance(name, str)
            or not all(part.isidentifier() for part in name.split("."))
            or not isinstance(options, Mapping)
            or not all(isinstance(key, str) for key in options)
            or not isinstance(options.get("enabled", True), bool)
        ):
            collector.add(
                diagnostic(
                    DiagnosticCode.INVALID_CONFIG_VALUE,
                    f"Invalid plugin {name!r}. Use a Python module name and an "
                    "options mapping with an optional boolean 'enabled' key.",
                    source=source.stem,
                )
            )
        elif options.get("enabled", True):
            enabled.append(name)
    return tuple(enabled)


def _page_size(value: object) -> int:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, str))
        or not str(value).isdecimal()
        or int(value) < 1
    ):
        msg = "must be a positive integer"
        raise ValueError(msg)
    return int(value)


def resolve_config(
    source: ConfigSource,
    collector: DiagnosticCollector,
    *,
    cli_values: Mapping[str, object] | None = None,
) -> Config:
    """Resolve every scalar setting and assemble the interim configuration tree."""
    supplied_cli_values = {} if cli_values is None else cli_values
    resolver = _ScalarResolver(source.parser, collector, supplied_cli_values)
    root = source.resolution_root

    site = SiteConfig(
        name=resolver.setting(
            "site.name", rtype=as_str, default=root.name, validator=non_empty
        ),
        description=resolver.optional("site.description", rtype=as_str),
        url=resolver.optional("site.url", rtype=as_str, validator=_site_url),
        author=resolver.optional("site.author", rtype=as_str),
        copyright=resolver.optional("site.copyright", rtype=as_str),
    )

    docs_root = resolver.setting(
        "content.docs_root", rtype=as_str, default="docs", validator=non_empty
    )
    site_root = resolver.setting(
        "content.site_root", rtype=as_str, default="site", validator=non_empty
    )
    not_found = resolver.setting(
        "content.not_found",
        rtype=as_str,
        default="404.html",
        validator=within_root,
    )
    content = ContentConfig(
        docs_root=(root / docs_root).resolve(),
        site_root=(root / site_root).resolve(),
        include=(),
        nav=None,
        exclude=(),
        not_found=PurePosixPath(not_found),
        assets=resolver.setting(
            "content.assets", rtype=as_str, default="assets", validator=_asset_directory
        ),
        remove_prefix=resolver.optional(
            "content.remove_prefix", rtype=as_str, validator=_regex
        ),
        remove_suffix=resolver.optional(
            "content.remove_suffix", rtype=as_str, validator=_regex
        ),
        casefold_urls=resolver.setting(
            "content.casefold_urls", rtype=as_bool, default=True
        ),
        non_ascii_urls=resolver.setting(
            "content.non_ascii_urls",
            rtype=as_str,
            default="warn",
            validator=one_of("allow", "warn", "error"),
        ),
    )

    repo_present = _repo_is_present(source.parser, supplied_cli_values)
    if repo_present:
        repo_url = resolver.required("repo.url", rtype=as_str, validator=absolute_url)
    else:
        repo_url = resolver.optional("repo.url", rtype=as_str, validator=absolute_url)
    repo_name = resolver.setting(
        "repo.name",
        rtype=as_str,
        default=_repo_name(repo_url),
        validator=non_empty,
    )
    repo_provider = resolver.optional(
        "repo.provider", rtype=as_str, default=_repo_provider(repo_url)
    )
    repo_branch = resolver.setting(
        "repo.branch", rtype=as_str, default="main", validator=non_empty
    )
    repo_edit_path = resolver.optional(
        "repo.edit_path", rtype=as_str, validator=within_root
    )
    repo = (
        RepoConfig(
            url=repo_url,
            name=repo_name,
            provider=repo_provider,
            branch=repo_branch,
            edit_path=(
                None if repo_edit_path is None else PurePosixPath(repo_edit_path)
            ),
        )
        if repo_present and repo_url is not None
        else None
    )

    logo = resolver.optional("theme.logo", rtype=as_str, validator=_image_path)
    favicon = resolver.optional("theme.favicon", rtype=as_str, validator=_image_path)
    theme = ThemeConfig(
        name=resolver.setting(
            "theme.name", rtype=as_str, default="neon", validator=non_empty
        ),
        overrides=_resolved_path(
            root, resolver.optional("theme.overrides", rtype=as_str)
        ),
        features=_theme_features(source, collector),
        palette={},
        icons=_theme_icons(source, collector, resolver),
        text=resolver.setting(
            "theme.text", rtype=as_str, default="Roboto", validator=non_empty
        ),
        code=resolver.setting(
            "theme.code", rtype=as_str, default="Roboto Mono", validator=non_empty
        ),
        logo=None if logo is None else PurePosixPath(logo),
        favicon=None if favicon is None else PurePosixPath(favicon),
    )

    markdown = MarkdownConfig(
        extensions=DEFAULT_MARKDOWN_EXTENSIONS,
        extension_config={},
        mermaid=resolver.setting("markdown.mermaid", rtype=as_bool, default=False),
    )

    i18n_default = resolver.setting(
        "i18n.default", rtype=as_str, default="en", validator=_language_tag
    )
    i18n_fallback = resolver.setting("i18n.fallback", rtype=as_bool, default=True)
    locale_codes = _locale_codes(source.parser)
    locales = tuple(
        LocaleConfig(
            code=code,
            name=code,
            flag=None,
            docs_dir=content.docs_root,
            nav=None,
        )
        for code in locale_codes
    )
    if i18n_default not in locale_codes and "i18n.default" not in resolver.failed:
        collector.add(
            diagnostic(
                DiagnosticCode.INVALID_CONFIG_VALUE,
                f"'i18n.default' must name a configured locale, got {i18n_default!r}",
            )
        )
    i18n = I18nConfig(
        default=i18n_default,
        fallback=i18n_fallback,
        locales=locales,
    )

    versions = VersionsConfig(
        provider=resolver.setting(
            "versions.provider",
            rtype=as_str,
            default="git",
            validator=one_of("git", "json"),
        ),
        branch=resolver.setting(
            "versions.branch", rtype=as_str, default="gh-pages", validator=non_empty
        ),
        default=resolver.optional(
            "versions.default", rtype=as_str, validator=non_empty
        ),
    )

    assets = AssetsConfig(
        offline=resolver.setting("assets.offline", rtype=as_bool, default=False),
        vendor_dir=PurePosixPath(
            resolver.setting(
                "assets.vendor_dir",
                rtype=as_str,
                default="assets/vendor",
                validator=within_root,
            )
        ),
    )

    default_translation, alternate_translations = _translations(
        source.parser.data, collector
    )
    blog = None
    if "blog" in source.parser.data:
        blog = BlogConfig(
            resolver.setting("blog.page_size", rtype=_page_size, default=10)
        )
    return Config(
        site=site,
        content=content,
        repo=repo,
        theme=theme,
        markdown=markdown,
        i18n=i18n,
        versions=versions,
        assets=assets,
        plugins=_plugins(source, collector),
        config_stem=source.stem,
        resolution_root=root,
        default_translation=default_translation,
        alternate_translations=alternate_translations,
        blog=blog,
    )
