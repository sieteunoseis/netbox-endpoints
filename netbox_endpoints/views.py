"""Views for NetBox Endpoints plugin."""

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
from django.views import View
from netbox.views import generic

from .filtersets import EndpointFilterSet, EndpointTypeFilterSet
from .forms import (
    EndpointBulkEditForm,
    EndpointFilterForm,
    EndpointForm,
    EndpointImportForm,
    EndpointTypeBulkEditForm,
    EndpointTypeFilterForm,
    EndpointTypeForm,
    EndpointTypeImportForm,
    VoceraImportForm,
)
from .models import Endpoint, EndpointType
from .tables import EndpointTable, EndpointTypeTable
from .vocera import STATUS_MAP, decode, run_import, vocera_configured

#
# EndpointType Views
#


class EndpointTypeListView(generic.ObjectListView):
    """List view for EndpointType objects."""

    queryset = EndpointType.objects.annotate(endpoint_count=Count("endpoints")).prefetch_related("manufacturer", "tags")
    table = EndpointTypeTable
    filterset = EndpointTypeFilterSet
    filterset_form = EndpointTypeFilterForm


class EndpointTypeView(generic.ObjectView):
    """Detail view for EndpointType objects."""

    queryset = EndpointType.objects.prefetch_related("manufacturer", "default_platform", "tags")

    def get_extra_context(self, request, instance):
        endpoints = Endpoint.objects.filter(endpoint_type=instance)
        endpoints_table = EndpointTable(endpoints)
        endpoints_table.configure(request)

        return {
            "endpoints_table": endpoints_table,
            "endpoint_count": endpoints.count(),
        }


class EndpointTypeEditView(generic.ObjectEditView):
    """Create/Edit view for EndpointType objects."""

    queryset = EndpointType.objects.all()
    form = EndpointTypeForm


class EndpointTypeDeleteView(generic.ObjectDeleteView):
    """Delete view for EndpointType objects."""

    queryset = EndpointType.objects.all()


class EndpointTypeBulkImportView(generic.BulkImportView):
    """Bulk import view for EndpointType objects."""

    queryset = EndpointType.objects.all()
    model_form = EndpointTypeImportForm


class EndpointTypeBulkEditView(generic.BulkEditView):
    """Bulk edit view for EndpointType objects."""

    queryset = EndpointType.objects.prefetch_related("manufacturer", "tags")
    filterset = EndpointTypeFilterSet
    table = EndpointTypeTable
    form = EndpointTypeBulkEditForm


class EndpointTypeBulkDeleteView(generic.BulkDeleteView):
    """Bulk delete view for EndpointType objects."""

    queryset = EndpointType.objects.all()
    filterset = EndpointTypeFilterSet
    table = EndpointTypeTable


#
# Endpoint Views
#


class EndpointListView(generic.ObjectListView):
    """List view for Endpoint objects."""

    queryset = Endpoint.objects.prefetch_related(
        "endpoint_type",
        "endpoint_type__manufacturer",
        "site",
        "location",
        "tenant",
        "contact",
        "primary_ip4",
        "tags",
    )
    table = EndpointTable
    filterset = EndpointFilterSet
    filterset_form = EndpointFilterForm
    template_name = "netbox_endpoints/endpoint_list.html"

    def get_extra_context(self, request):
        return {"vocera_configured": vocera_configured()}


class EndpointView(generic.ObjectView):
    """Detail view for Endpoint objects."""

    queryset = Endpoint.objects.prefetch_related(
        "endpoint_type",
        "endpoint_type__manufacturer",
        "site",
        "location",
        "tenant",
        "contact",
        "platform",
        "primary_ip4",
        "primary_ip6",
        "connected_interface",
        "tags",
    )


class EndpointEditView(generic.ObjectEditView):
    """Create/Edit view for Endpoint objects."""

    queryset = Endpoint.objects.all()
    form = EndpointForm


class EndpointDeleteView(generic.ObjectDeleteView):
    """Delete view for Endpoint objects."""

    queryset = Endpoint.objects.all()


class EndpointBulkImportView(generic.BulkImportView):
    """Bulk import view for Endpoint objects."""

    queryset = Endpoint.objects.all()
    model_form = EndpointImportForm


class EndpointBulkEditView(generic.BulkEditView):
    """Bulk edit view for Endpoint objects."""

    queryset = Endpoint.objects.prefetch_related("endpoint_type", "site", "tags")
    filterset = EndpointFilterSet
    table = EndpointTable
    form = EndpointBulkEditForm


class EndpointBulkDeleteView(generic.BulkDeleteView):
    """Bulk delete view for Endpoint objects."""

    queryset = Endpoint.objects.all()
    filterset = EndpointFilterSet
    table = EndpointTable


class WidgetEndpointsSummaryContentView(LoginRequiredMixin, View):
    """HTMX endpoint that returns endpoints summary widget content."""

    def get(self, request):
        from .widgets import get_endpoints_summary_context

        grouping = request.GET.get("grouping", "status")

        context = get_endpoints_summary_context(grouping=grouping)

        return HttpResponse(
            render_to_string(
                "netbox_endpoints/widgets/endpoints_summary_content.html",
                context,
                request=request,
            )
        )


class VoceraImportView(PermissionRequiredMixin, View):
    """Import a Vocera device export as-is: create new endpoints, update existing ones by MAC."""

    permission_required = ("netbox_endpoints.add_endpoint", "netbox_endpoints.change_endpoint")
    template_name = "netbox_endpoints/vocera_import.html"
    preview_limit = 25

    def get(self, request):
        return render(request, self.template_name, {"form": VoceraImportForm(), "status_map": STATUS_MAP})

    def post(self, request):
        form = VoceraImportForm(request.POST, request.FILES)
        context = {"form": form, "status_map": STATUS_MAP}
        if form.is_valid():
            cd = form.cleaned_data
            dry_run = cd["dry_run"]
            result = run_import(
                decode(cd["csv_file"].read()),
                endpoint_type=cd["endpoint_type"],
                site=cd["site"],
                skip_decommissioned=cd["skip_decommissioned"],
                commit=not dry_run,
            )
            context.update(
                {
                    "result": result,
                    "dry_run": dry_run,
                    "created_preview": result.created[: self.preview_limit],
                    "updated_preview": result.updated[: self.preview_limit],
                    "errors_preview": result.errors[:100],
                }
            )
            if not dry_run:
                messages.success(
                    request,
                    f"Vocera import: {len(result.created)} created, {len(result.updated)} updated, "
                    f"{result.unchanged} unchanged, {len(result.errors)} errors",
                )
        return render(request, self.template_name, context)
