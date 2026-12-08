from datetime import datetime, timezone
import logging
from typing import Callable, List, Optional, Tuple
from uuid import UUID
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import SessionLocal
from app.db.models.business import Business
from app.db.models.profile import Profile
from app.schemas.business import BusinessCreate, BusinessUpdate

logger = logging.getLogger(__name__)


class DuplicateBusinessNameError(ValueError):
    """Raised when a user tries to register or rename a business to an existing name they own."""
    pass


class BusinessService:
    @staticmethod
    def get_or_create_profile(
        db: Session, user_id: UUID, email: Optional[str] = None
    ) -> Profile:
        """Ensures an application profile exists for the authenticated user."""
        profile = db.scalars(select(Profile).where(Profile.id == user_id)).first()
        if not profile:
            profile = Profile(id=user_id, email=email)
            db.add(profile)
            db.commit()
            db.refresh(profile)
        return profile

    @staticmethod
    def _ensure_unique_name(
        db: Session,
        owner_id: UUID,
        name: str,
        exclude_business_id: Optional[UUID] = None,
    ) -> None:
        normalized = name.strip().lower()
        stmt = select(Business).where(
            Business.owner_id == owner_id,
            func.lower(func.trim(Business.name)) == normalized,
        )
        if exclude_business_id is not None:
            stmt = stmt.where(Business.id != exclude_business_id)
        existing = db.scalars(stmt).first()
        if existing:
            raise DuplicateBusinessNameError(
                f"You already have a registered business named '{name.strip()}'. Please choose a different name."
            )

    @staticmethod
    def _serialize_offerings(offerings) -> Optional[list]:
        if offerings is None:
            return None
        serialized = []
        for item in offerings:
            if hasattr(item, "model_dump"):
                serialized.append(item.model_dump())
            elif isinstance(item, dict):
                serialized.append(dict(item))
        return serialized

    @staticmethod
    def _serialize_submodel(val) -> Optional[dict]:
        if val is None:
            return None
        if hasattr(val, "model_dump"):
            return val.model_dump()
        if isinstance(val, dict):
            return dict(val)
        return None

    @staticmethod
    def create_business(
        db: Session, business_in: BusinessCreate, owner_id: UUID, owner_email: Optional[str] = None
    ) -> Business:
        # Guarantee profile exists for foreign key
        BusinessService.get_or_create_profile(db, owner_id, owner_email)

        # Prevent duplicate business names for the same user (case-insensitive)
        BusinessService._ensure_unique_name(db, owner_id=owner_id, name=business_in.name)

        offerings_data = BusinessService._serialize_offerings(business_in.products_services)
        pricing_summary = business_in.pricing_model
        if not pricing_summary and offerings_data:
            models = [o.get("pricing_model") for o in offerings_data if o.get("pricing_model")]
            if models:
                pricing_summary = ", ".join(dict.fromkeys(models))

        business = Business(
            owner_id=owner_id,
            name=business_in.name.strip(),
            industry=business_in.industry,
            description=business_in.description,
            website=business_in.website,
            location=business_in.location,
            contact_email=str(business_in.contact_email) if business_in.contact_email else None,
            contact_phone=business_in.contact_phone,
            company_size=business_in.company_size,
            operating_regions=business_in.operating_regions,
            products_services=offerings_data,
            pricing_model=pricing_summary,
            ideal_customer=BusinessService._serialize_submodel(business_in.ideal_customer),
            sales_preferences=BusinessService._serialize_submodel(business_in.sales_preferences),
            additional_context=business_in.additional_context,
            analysis_status="analyzing",
            analysis_result=None,
            analysis_error=None,
        )
        if business_in.calendly_url:
            business.calendly_url = business_in.calendly_url

        db.add(business)
        db.commit()
        db.refresh(business)
        return business

    @staticmethod
    def get_business(
        db: Session, business_id: UUID, owner_id: UUID
    ) -> Optional[Business]:
        stmt = select(Business).where(
            Business.id == business_id,
            Business.owner_id == owner_id
        )
        return db.scalars(stmt).first()

    @staticmethod
    def list_businesses(
        db: Session, owner_id: UUID, page: int = 1, page_size: int = 20
    ) -> Tuple[List[Business], int]:
        total_stmt = select(func.count(Business.id)).where(Business.owner_id == owner_id)
        total = db.scalar(total_stmt) or 0

        offset = (page - 1) * page_size
        stmt = (
            select(Business)
            .where(Business.owner_id == owner_id)
            .order_by(Business.created_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        items = list(db.scalars(stmt).all())
        return items, total

    @staticmethod
    def update_business(
        db: Session,
        business_id: UUID,
        business_in: BusinessUpdate,
        owner_id: UUID,
        reanalyze: bool = False,
    ) -> Optional[Business]:
        business = BusinessService.get_business(db, business_id, owner_id)
        if not business:
            return None

        update_data = business_in.model_dump(exclude_unset=True)
        if "name" in update_data and update_data["name"] is not None:
            BusinessService._ensure_unique_name(
                db,
                owner_id=owner_id,
                name=update_data["name"],
                exclude_business_id=business.id,
            )

        for field, value in update_data.items():
            if field == "products_services" and value is not None:
                value = BusinessService._serialize_offerings(value)
            elif field in ("ideal_customer", "sales_preferences") and value is not None:
                value = BusinessService._serialize_submodel(value)
            elif field == "contact_email" and value is not None:
                value = str(value)
            setattr(business, field, value)

        if reanalyze:
            business.analysis_status = "analyzing"
            business.analysis_error = None

        db.commit()
        db.refresh(business)
        return business

    @staticmethod
    def delete_business(
        db: Session, business_id: UUID, owner_id: UUID
    ) -> bool:
        business = BusinessService.get_business(db, business_id, owner_id)
        if not business:
            return False

        db.delete(business)
        db.commit()
        return True

    @staticmethod
    def mark_analysis_pending(
        db: Session, business_id: UUID, owner_id: UUID
    ) -> Optional[Business]:
        business = BusinessService.get_business(db, business_id, owner_id)
        if not business:
            return None

        business.analysis_status = "analyzing"
        business.analysis_error = None
        db.commit()
        db.refresh(business)
        return business

    @staticmethod
    def build_analysis_input(business: Business):
        from ai.core.schemas.business_intelligence import BusinessProfileInput

        products_list: List[str] = []
        differentiators_list: List[str] = []
        pricing_parts: List[str] = []
        if business.pricing_model:
            pricing_parts.append(business.pricing_model)

        for item in (business.products_services or []):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            desc = str(item.get("description") or "").strip()
            problem = str(item.get("customer_problem") or "").strip()
            usp = str(item.get("usp") or "").strip()
            p_model = str(item.get("pricing_model") or "").strip()
            p_range = str(item.get("price_range") or "").strip()
            summary = name
            if desc:
                summary = f"{summary}: {desc}" if summary else desc
            if problem:
                summary = f"{summary} (Solves: {problem})" if summary else problem
            if summary:
                products_list.append(summary)
            if usp:
                differentiators_list.append(usp)
            if p_model or p_range:
                pricing_parts.append(" ".join(p for p in (p_model, p_range) if p))

        icp = business.ideal_customer if isinstance(business.ideal_customer, dict) else {}
        target_industries = icp.get("industries") or []
        target_sizes = icp.get("company_sizes") or []
        buyer_personas = icp.get("buyer_personas") or []
        target_regions = icp.get("target_regions") or business.operating_regions or []

        target_market_parts = []
        if target_industries:
            target_market_parts.append("Industries: " + ", ".join(str(x) for x in target_industries))
        if buyer_personas:
            target_market_parts.append("Buyer Personas: " + ", ".join(str(x) for x in buyer_personas))
        if icp.get("pain_points"):
            target_market_parts.append("Pain Points: " + ", ".join(str(x) for x in icp["pain_points"]))

        sales_prefs = business.sales_preferences if isinstance(business.sales_preferences, dict) else {}
        sales_context_parts = []
        if sales_prefs.get("tone"):
            sales_context_parts.append(f"Preferred tone: {sales_prefs['tone']}")
        if sales_prefs.get("languages"):
            sales_context_parts.append("Languages: " + ", ".join(str(x) for x in sales_prefs["languages"]))

        return BusinessProfileInput(
            business_name=business.name,
            business_description=business.description or "",
            products_or_services=products_list or None,
            target_market="; ".join(target_market_parts) if target_market_parts else None,
            target_geography=", ".join(str(x) for x in target_regions) if target_regions else business.location,
            industry=business.industry,
            company_size=", ".join(str(x) for x in target_sizes) if target_sizes else business.company_size,
            pricing_information="; ".join(dict.fromkeys(pricing_parts)) if pricing_parts else None,
            differentiators=list(dict.fromkeys(differentiators_list)) if differentiators_list else None,
            existing_sales_context="; ".join(sales_context_parts) if sales_context_parts else None,
            additional_context=business.additional_context,
        )

    @staticmethod
    def create_intelligence_service():
        from ai.services.business_intelligence import BusinessIntelligenceService
        return BusinessIntelligenceService()

    @staticmethod
    def run_business_analysis(
        business_id: UUID,
        session_factory: Optional[Callable[[], Session]] = None,
        intelligence_service_factory: Optional[Callable] = None,
    ) -> None:
        """
        Runs AI business analysis in the background and persists status ('ready' or 'failed').
        Never raises uncaught exceptions so background execution cannot crash or roll back registration.
        """
        make_session = session_factory or SessionLocal
        make_service = intelligence_service_factory or BusinessService.create_intelligence_service
        db: Session = make_session()
        try:
            business = db.scalars(select(Business).where(Business.id == business_id)).first()
            if not business:
                return

            profile_input = BusinessService.build_analysis_input(business)
            service = make_service()
            output = service.analyze_sync(profile_input)

            business.analysis_status = "ready"
            business.analysis_result = output.model_dump(mode="json")
            business.analysis_error = None
            business.analyzed_at = datetime.now(timezone.utc)
            db.commit()
        except Exception as exc:
            logger.warning("Background AI business analysis failed for business %s: %s", business_id, exc)
            try:
                db.rollback()
                business = db.scalars(select(Business).where(Business.id == business_id)).first()
                if business:
                    business.analysis_status = "failed"
                    business.analysis_error = (
                        "AI business analysis is currently unavailable. "
                        "Your business has been saved and you can retry analysis anytime."
                    )
                    db.commit()
            except Exception as persist_exc:
                logger.error("Failed to record AI analysis failure for business %s: %s", business_id, persist_exc)
        finally:
            db.close()
