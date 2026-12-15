"""URL routes for weather_routing."""

from django.urls import path

from weather_routing.views import EvaluateWeatherRoutesView, HealthView

urlpatterns = [
    path('health/', HealthView.as_view(), name='health'),
    path('routes/evaluate/', EvaluateWeatherRoutesView.as_view(), name='evaluate-routes'),
]
