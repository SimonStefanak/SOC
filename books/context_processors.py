"""Values every template can use."""

from .models import Profile


def site_theme(request):
    """The signed-in reader's colour theme, for <html data-theme="...">.
    Empty for the default look (and for visitors who aren't logged in)."""
    theme = ""
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        theme = Profile.objects.filter(user=user).values_list("theme", flat=True).first() or ""
    if theme == Profile.Theme.DEFAULT:
        theme = ""
    return {"site_theme": theme}
