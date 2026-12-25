"""Theme labels keyed by the primary language subtag."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from neon_ssg.lib.config import DefaultTranslation

_LABELS = {
    "en": {
        "annotation": "Annotation",
        "skip": "Skip to content",
        "search": "Search documentation",
        "searching": "Searching…",
        "results": "Results",
        "empty": "No matching pages.",
        "unavailable": "Search unavailable. Try again.",
        "appearance": "Appearance",
        "system": "System",
        "light": "Light",
        "dark": "Dark",
        "navigation": "Site navigation",
        "browse": "Browse documentation",
        "toc": "On this page",
        "breadcrumb": "Breadcrumb",
        "edit": "Edit this page",
        "top": "Back to top",
        "language": "Language",
        "copy": "Copy code",
        "copied": "Copied",
        "manual_copy": "Code selected. Use your copy shortcut.",
        "blog": "Blog",
        "archive": "Archive",
        "previous": "Previous",
        "next": "Next",
        "draft": "Draft",
        "no_posts": "No posts yet.",
        "feed": "Atom feed",
    },
    "fr": {
        "annotation": "Annotation",
        "skip": "Aller au contenu",
        "search": "Rechercher dans la documentation",
        "searching": "Recherche…",
        "results": "Résultats",
        "empty": "Aucune page trouvée.",
        "unavailable": "Recherche indisponible. Réessayez.",
        "appearance": "Apparence",
        "system": "Système",
        "light": "Clair",
        "dark": "Sombre",
        "navigation": "Navigation du site",
        "browse": "Parcourir la documentation",
        "toc": "Sur cette page",
        "breadcrumb": "Fil d'Ariane",
        "edit": "Modifier cette page",
        "top": "Retour en haut",
        "language": "Langue",
        "copy": "Copier le code",
        "copied": "Copié",
        "manual_copy": "Code sélectionné. Utilisez le raccourci de copie.",
        "blog": "Blog",
        "archive": "Archives",
        "previous": "Précédent",
        "next": "Suivant",
        "draft": "Brouillon",
        "no_posts": "Aucun article pour le moment.",
        "feed": "Flux Atom",
    },
    "el": {
        "annotation": "Σημείωση",
        "skip": "Μετάβαση στο περιεχόμενο",
        "search": "Αναζήτηση στην τεκμηρίωση",
        "searching": "Αναζήτηση…",
        "results": "Αποτελέσματα",
        "empty": "Δεν βρέθηκαν σελίδες.",
        "unavailable": "Αναζήτηση μη διαθέσιμη.",
        "appearance": "Εμφάνιση",
        "system": "Σύστημα",
        "light": "Φωτεινή",
        "dark": "Σκοτεινή",
        "navigation": "Πλοήγηση",
        "browse": "Περιήγηση στην τεκμηρίωση",
        "toc": "Σε αυτή τη σελίδα",
        "breadcrumb": "Διαδρομή",
        "edit": "Επεξεργασία σελίδας",
        "top": "Επιστροφή στην κορυφή",
        "language": "Γλώσσα",
        "copy": "Αντιγραφή κώδικα",
        "copied": "Αντιγράφηκε",
        "manual_copy": "Χρησιμοποιήστε τη συντόμευση αντιγραφής.",
        "blog": "Ιστολόγιο",
        "archive": "Αρχείο",
        "previous": "Προηγούμενο",
        "next": "Επόμενο",
        "draft": "Πρόχειρο",
        "no_posts": "Δεν υπάρχουν ακόμη άρθρα.",
        "feed": "Ροή Atom",
    },
    "ar": {
        "annotation": "ملاحظة",
        "skip": "تخطّ إلى المحتوى",
        "search": "بحث في التوثيق",
        "searching": "جارٍ البحث…",
        "results": "النتائج",
        "empty": "لا توجد صفحات مطابقة.",
        "unavailable": "البحث غير متاح. حاول مرة أخرى.",
        "appearance": "المظهر",
        "system": "النظام",
        "light": "فاتح",
        "dark": "داكن",
        "navigation": "التنقل في الموقع",
        "browse": "تصفح التوثيق",
        "toc": "في هذه الصفحة",
        "breadcrumb": "مسار التنقل",
        "edit": "تعديل هذه الصفحة",
        "top": "العودة إلى الأعلى",
        "language": "اللغة",
        "copy": "نسخ الشفرة",
        "copied": "تم النسخ",
        "manual_copy": "تم تحديد الشفرة. استخدم اختصار النسخ.",
        "blog": "المدونة",
        "archive": "الأرشيف",
        "previous": "السابق",
        "next": "التالي",
        "draft": "مسودة",
        "no_posts": "لا توجد مقالات بعد.",
        "feed": "موجز Atom",
    },
}


def direction(language: str) -> str:
    primary = language.partition("-")[0].lower()
    return "rtl" if primary in {"ar", "fa", "he", "ur", "ps", "dv", "yi"} else "ltr"


def labels(language: str, locale: DefaultTranslation | None) -> dict[str, str]:
    primary = language.partition("-")[0].lower()
    result = dict(_LABELS.get(primary, _LABELS["en"]))
    if locale is not None and locale.ui is not None:
        result.update(locale.ui)
    return result
