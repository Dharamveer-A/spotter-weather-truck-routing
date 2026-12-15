"""DRF serializers for Weather-Aware Truck Routing."""

from datetime import timezone
from rest_framework import serializers


class WeatherRouteRequestSerializer(serializers.Serializer):
    origin = serializers.CharField(max_length=200)
    destination = serializers.CharField(max_length=200)
    departure_time = serializers.DateTimeField(
        help_text='ISO-8601 departure datetime (defaults to UTC if naive).'
    )
    load_weight_lbs = serializers.FloatField(min_value=0.0, max_value=120000.0)
    sample_interval_miles = serializers.ChoiceField(
        choices=[10, 25, 50],
        default=25,
    )

    def validate_departure_time(self, value):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
