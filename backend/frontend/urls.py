from django.urls import path

from . import views

app_name = "frontend"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("dashboard/", views.role_router_view, name="role_router"),
    path("athlete/home/", views.athlete_home_view, name="athlete_home"),
    path("staff/home/", views.staff_home_view, name="staff_home"),
    path("staff/coming-soon/<slug:slug>/", views.portal_coming_soon_view, name="portal_coming_soon"),
    path("staff/athletes/create/", views.staff_athlete_create_view, name="staff_athlete_create"),
    path("staff/athletes/<int:athlete_id>/", views.staff_athlete_detail_view, name="staff_athlete_detail"),
    path("staff/athletes/<int:athlete_id>/programme/", views.staff_start_programme_view, name="staff_start_programme"),
    path("staff/athletes/<int:athlete_id>/edit/", views.staff_athlete_update_view, name="staff_athlete_update"),
    path("staff/athletes/<int:athlete_id>/delete/", views.staff_athlete_delete_view, name="staff_athlete_delete"),

    path("staff/mtq/upload/", views.mtq_upload_view, name="mtq_upload"),
    path("staff/mtq/<int:assessment_id>/", views.mtq_assessment_view, name="mtq_assessment"),
    path("staff/mtq/<int:assessment_id>/reports/", views.mtq_add_reports_view, name="mtq_assessment_add_reports"),
    path("staff/mtq/<int:assessment_id>/summary/", views.mtq_create_summary_view, name="mtq_assessment_summary"),
    path("mentor/home/", views.mentor_home_view, name="mentor_home"),
    path("staff/summaries/<int:summary_id>/", views.summary_edit_view, name="summary_edit"),
    path("staff/assessments/create/", views.assessment_session_create_view, name="assessment_create"),
    path("staff/assessments/<int:session_id>/capture/", views.assessment_capture_view, name="assessment_capture"),
    path("staff/assessments/<int:session_id>/publish/", views.assessment_publish_view, name="assessment_publish"),
    path("staff/assessments/<int:session_id>/results/", views.assessment_results_view, name="assessment_results"),
    path(
        "staff/assessments/protocol-metrics/",
        views.protocol_metric_definition_partial,
        name="protocol_metric_partial",
    ),
    path("pillars/<slug:slug>/", views.pillar_detail_view, name="pillar_detail"),
    path("privacy/", views.privacy_page_view, name="privacy"),
    path("terms/", views.terms_page_view, name="terms"),
    path("contact/", views.contact_page_view, name="contact_page"),
    path("enquire/", views.enquire_view, name="enquire"),
    path("athlete/session/<int:session_id>/", views.athlete_session_detail_view, name="athlete_session_detail"),
    path(
    "staff/assessments/athlete-enrollments/",
    views.athlete_enrollment_partial,
    name="athlete_enrollment_partial",
    ),
    path(
    "staff/assessments/domain-framework-protocol/",
    views.domain_framework_protocol_partial,
    name="domain_framework_protocol_partial",
    ),
    path("staff/assessments/<int:session_id>/mark-complete/", views.assessment_mark_complete_view, name="assessment_mark_complete"),
]