# app/schema.py
from drf_yasg.generators import OpenAPISchemaGenerator
from .views import get_allowed_features


class PermissionBasedSchemaGenerator(OpenAPISchemaGenerator):

    def get_endpoints(self, request):
        endpoints = super().get_endpoints(request)
        return endpoints
