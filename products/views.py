from rest_framework import viewsets, permissions, filters, response, decorators, status
from rest_framework.parsers import JSONParser
from rest_framework.renderers import JSONRenderer
from rest_framework_xml.parsers import XMLParser
from rest_framework_xml.renderers import XMLRenderer

from django_filters.rest_framework import DjangoFilterBackend
from django.db.models import Avg, Count, FloatField
from django.db.models.functions import Coalesce

from drf_spectacular.utils import (
    extend_schema,
    extend_schema_view,
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
)

from .models import Product, Review
from .serializers import ProductSerializer, ReviewSerializer
from .permissions import IsOwnerOrReadOnly


@extend_schema_view(
    list=extend_schema(
        tags=["Products"],
        summary="Lister les produits",
        description="Supporte pagination (?page=) et tri (?ordering=price, -created_at, name).",
        responses={200: OpenApiResponse(response=ProductSerializer(many=True))},
        parameters=[
            OpenApiParameter(
                name="ordering",
                description="Tri (ex: price, -created_at, name)",
                required=False,
                type=str,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="name",
                description="Filtrer par nom",
                required=False,
                type=str,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="price",
                description="Filtrer par prix",
                required=False,
                type=str,
                location=OpenApiParameter.QUERY,
            ),
            OpenApiParameter(
                name="min_rating",
                description="Filtrer par note moyenne minimale",
                required=False,
                type=float,
                location=OpenApiParameter.QUERY,
            ),
        ],
    ),
    retrieve=extend_schema(tags=["Products"], summary="Détail produit"),
    create=extend_schema(
        tags=["Products"],
        summary="Créer un produit",
        request={"application/json": ProductSerializer, "application/xml": ProductSerializer},
        responses={201: OpenApiResponse(response=ProductSerializer)},
    ),
    update=extend_schema(tags=["Products"], summary="Mettre à jour un produit"),
    partial_update=extend_schema(tags=["Products"], summary="Modifier partiellement un produit"),
    destroy=extend_schema(tags=["Products"], summary="Supprimer un produit"),
)
class ProductViewSet(viewsets.ModelViewSet):
    queryset = Product.objects.all().order_by("-created_at")
    serializer_class = ProductSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    parser_classes = [JSONParser, XMLParser]
    renderer_classes = [JSONRenderer, XMLRenderer]

    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    ordering_fields = ["created_at", "price", "name"]
    ordering = ["-created_at"]
    filterset_fields = ["name", "price"]

    def get_queryset(self):
        qs = super().get_queryset()
        qs = qs.annotate(
            avg_rating=Coalesce(Avg("reviews__rating"), 0.0, output_field=FloatField()),
            reviews_count=Count("reviews"),
        )

        min_rating = self.request.query_params.get("min_rating")
        if min_rating:
            try:
                qs = qs.filter(avg_rating__gte=float(min_rating))
            except ValueError:
                pass
        return qs

    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(
    tags=["Products"],
    summary="Obtenir la note moyenne d’un produit",
    description="Retourne la moyenne des notes et le nombre total d’avis pour un produit donné.",
    responses={200: OpenApiResponse(description="Moyenne et nombre d’avis")}
    )
    @decorators.action(detail=True, methods=["get"], url_path="rating")
    def rating(self, request, pk=None):
        product = self.get_object()
        data = {
            "product_id": product.id,
            "avg_rating": getattr(product, "avg_rating", None)
                          or product.reviews.aggregate(avg=Avg("rating"))["avg"]
                          or 0.0,
            "count": product.reviews.count(),
        }
        return response.Response(data)

    
    @extend_schema(
    tags=["Products"],
    summary="Lister les avis d’un produit",
    description="Retourne tous les avis associés à un produit donné, triés par date de création.",
    responses={200: OpenApiResponse(response=ReviewSerializer(many=True))}
    )
    @decorators.action(detail=True, methods=["get"], url_path="reviews")
    def product_reviews(self, request, pk=None):
        product = self.get_object()
        qs = product.reviews.all().order_by("-created_at")
        ser = ReviewSerializer(qs, many=True)
        return response.Response(ser.data)


class ReviewViewSet(viewsets.ModelViewSet):
    queryset = Review.objects.select_related("product", "user").all()
    serializer_class = ReviewSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly, IsOwnerOrReadOnly]

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
