from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/dashboard")
async def dashboard_home(request: Request):
    # Default landing page is the campaigns list.
    return templates.TemplateResponse("campaigns.html", {"request": request})


@router.get("/dashboard/settings")
async def dashboard_settings(request: Request):
    return templates.TemplateResponse("settings.html", {"request": request})


@router.get("/dashboard/campaigns")
async def dashboard_campaigns(request: Request):
    return templates.TemplateResponse("campaigns.html", {"request": request})


@router.get("/dashboard/campaigns/new")
async def dashboard_new_campaign(request: Request):
    return templates.TemplateResponse("campaign_form.html", {"request": request, "campaign_id": None})


@router.get("/dashboard/campaigns/{campaign_id}/edit")
async def dashboard_edit_campaign(request: Request, campaign_id: int):
    return templates.TemplateResponse(
        "campaign_form.html", {"request": request, "campaign_id": campaign_id}
    )
