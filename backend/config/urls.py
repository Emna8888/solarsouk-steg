"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

from django.contrib import admin
from django.urls import include, path

from tunisovereign_core.schema_graphql import graphql_view

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("tunisovereign_core.urls")),
    path("graphql/", graphql_view),
]
