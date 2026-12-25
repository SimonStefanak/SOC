from django.urls import path
from django.views.generic import RedirectView, TemplateView

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("book/<int:book_id>/", views.book, name="book"),
    path("book/<int:book_id>/finish/", views.finish_book, name="finish_book"),
    path("book/<int:book_id>/start/", views.start_book, name="start_book"),
    path("book/<int:book_id>/quick/", views.quick_update, name="quick_update"),
    path("book/<int:book_id>/reviews/", views.book_reviews, name="book_reviews"),
    path("review/<int:review_id>/like/", views.like_review, name="like_review"),
    path("review/<int:review_id>/delete/", views.delete_review, name="delete_review"),
    path("search/", views.search, name="search"),
    path("search/suggest/", views.search_suggest, name="search_suggest"),
    # an author's books ("path" so names with a slash still work) and a series' books
    path("author/<path:name>/", views.author, name="author"),
    path("series/<int:series_id>/", views.series, name="series"),
    path("top-100/", views.top_list, name="top_100"),
    path("recommended/", views.recommended, name="recommended"),
    path("lists/genres/", views.genre_lists_page, name="genre_lists"),
    path("lists/genres/<slug:slug>/", views.genre_list, name="genre_list"),
    path("lists/<slug:slug>/", views.book_list, name="book_list"),
    path("data-sources/", TemplateView.as_view(template_name="books/pages/data_sources.html"), name="data_sources"),
    path("privacy/", TemplateView.as_view(template_name="books/pages/privacy.html"), name="privacy"),
    path("feedback/", views.feedback, name="feedback"),
    path("add-book/", views.add_book, name="add_book"),
    # admins only (views.staff_only): everyone else gets a 404
    path("staff/community/", views.staff_community, name="staff_community"),
    path("staff/feedback/", views.staff_feedback, name="staff_feedback"),     # opens Bugs
    path("staff/feedback/<slug:section>/", views.staff_feedback, name="staff_feedback_section"),
    path("accounts/register/", views.register, name="register"),
    path("want/", views.to_be_read, name="to_be_read"),
    # old address of the Want page, kept so existing links and bookmarks still work
    path("to-be-read/", RedirectView.as_view(pattern_name="to_be_read", query_string=True, permanent=True)),
    path("finished/", views.finished, name="finished"),
    path("liked/", views.liked, name="liked"),
    # the reader's own lists (Lists -> Other)
    path("my-lists/", views.my_lists, name="my_lists"),
    path("my-lists/new/", views.edit_my_list, name="new_my_list"),
    path("my-lists/source/", views.list_source, name="list_source"),
    path("my-lists/<int:list_id>/", views.my_list, name="my_list"),
    path("my-lists/<int:list_id>/edit/", views.edit_my_list, name="edit_my_list"),
    path("my-lists/<int:list_id>/delete/", views.delete_my_list, name="delete_my_list"),
    path("calendar/", views.calendar, name="calendar"),
    path("profile/", views.profile, name="profile"),
    path("profile/edit/", views.edit_profile, name="edit_profile"),
]
