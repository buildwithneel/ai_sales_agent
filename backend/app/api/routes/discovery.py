from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser, get_current_user
from app.db.database import get_db
from app.schemas.discovery import DiscoveryScanRequest, DiscoveryScanResponse, DiscoveredLeadEnrichment
from app.services.discovery_service import DiscoveryService

router = APIRouter(prefix="/discovery", tags=["Discovery"])

@router.post("/scan", response_model=DiscoveryScanResponse, status_code=status.HTTP_200_OK)
def scan_public_sources(
    payload: DiscoveryScanRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Scans public ToS-compliant sources (LinkedIn posts, B2B RFP portals, freelance job boards)
    for posted requirements matching keywords, industry, and location.
    Enriches each discovered lead with 11 mandatory fields (or 'unavailable') and persists to the user's workspace.
    """
    return DiscoveryService.scan_public_sources(
        db=db,
        request=payload,
        owner_id=current_user.id,
    )

@router.get("/leads", response_model=List[DiscoveredLeadEnrichment], status_code=status.HTTP_200_OK)
def get_discovered_leads(
    industry: Optional[str] = Query(None, description="Filter by industry"),
    location: Optional[str] = Query(None, description="Filter by location"),
    keyword: Optional[str] = Query(None, description="Filter by keyword"),
    limit: int = Query(50, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Returns discovered leads owned by the authenticated user with their enriched attributes.
    """
    return DiscoveryService.get_discovered_leads(
        db=db,
        owner_id=current_user.id,
        industry=industry,
        location=location,
        keyword=keyword,
        limit=limit,
    )
