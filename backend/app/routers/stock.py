"""Existencias por ubicación: saldos, movimientos y traslados."""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from .. import models as m
from .. import schemas as s
from ..database import get_db
from ..auth import CurrentUser, current_user
from ..common import (
    Page,
    apply_stock_movement,
    apply_stock_transfer,
    fetch_page,
    pagination,
    validate_quantity_product,
)


router = APIRouter(prefix="/api")

# ============================================================
# MOVIMIENTOS DE EXISTENCIAS
# ============================================================


@router.get(
    "/products/{product_id}/balances",
    response_model=list[s.StockBalanceOut],
    tags=["Existencias"],
)
def list_product_balances(product_id: int, db: Session = Depends(get_db)):
    product = validate_quantity_product(db.get(m.Product, product_id))

    stmt = (
        select(m.StockBalance)
        .options(
            selectinload(m.StockBalance.location).selectinload(m.Location.parent)
        )
        .where(m.StockBalance.product_id == product.id)
        .order_by(m.StockBalance.location_id.nullsfirst())
    )
    balances = db.scalars(stmt).all()

    return [
        {
            "product_id": balance.product_id,
            "location_id": balance.location_id,
            "location_name": balance.location.name if balance.location else None,
            "parent_name": (
                balance.location.parent.name
                if balance.location and balance.location.parent
                else None
            ),
            "location_type": (
                balance.location.location_type if balance.location else None
            ),
            "quantity": balance.quantity,
            "verified": balance.verified,
            "updated_at": balance.updated_at,
        }
        for balance in balances
    ]


@router.post(
    "/products/{product_id}/movements",
    response_model=s.MovementOut,
    status_code=201,
    tags=["Existencias"],
)
def create_movement(
    product_id: int,
    payload: s.MovementCreate,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(current_user),
):
    product = validate_quantity_product(db.get(m.Product, product_id))
    movement = apply_stock_movement(
        db, product, payload.location_id, payload.movement_type, payload.quantity, payload.note, user.id,
    )
    db.commit()
    db.refresh(movement)
    return movement


@router.get(
    "/products/{product_id}/movements",
    response_model=list[s.MovementOut],
    tags=["Existencias"],
)
def list_movements(
    product_id: int,
    response: Response,
    location_id: int | None = None,
    page: Page = Depends(pagination),
    db: Session = Depends(get_db),
):
    if db.get(m.Product, product_id) is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    stmt = select(m.StockMovement).where(m.StockMovement.product_id == product_id)
    if location_id is not None:
        stmt = stmt.where(m.StockMovement.location_id == location_id)
    return fetch_page(db, stmt.order_by(m.StockMovement.created_at.desc(), m.StockMovement.id.desc()), page, response)


@router.post(
    "/products/{product_id}/transfers",
    response_model=s.StockTransferOut,
    status_code=201,
    tags=["Existencias"],
)
def create_stock_transfer(
    product_id: int,
    payload: s.StockTransferCreate,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(current_user),
):
    """Traslada stock entre dos ubicaciones con una única transacción."""
    product = validate_quantity_product(db.get(m.Product, product_id))
    transfer = apply_stock_transfer(
        db, product, payload.source_location_id, payload.destination_location_id,
        payload.quantity, payload.note, user.id,
    )

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="No se pudo registrar el traslado por un conflicto de datos. Actualizá los saldos e intentá nuevamente.",
        ) from exc
    except Exception:
        db.rollback()
        raise

    transfer = db.scalar(
        select(m.StockTransfer)
        .options(
            selectinload(m.StockTransfer.source_location).selectinload(m.Location.parent),
            selectinload(m.StockTransfer.destination_location).selectinload(m.Location.parent),
        )
        .where(m.StockTransfer.id == transfer.id)
    )
    return {
        "id": transfer.id,
        "product_id": transfer.product_id,
        "source_location_id": transfer.source_location_id,
        "source_location_name": (
            transfer.source_location.name if transfer.source_location else None
        ),
        "source_parent_name": (
            transfer.source_location.parent.name
            if transfer.source_location and transfer.source_location.parent
            else None
        ),
        "destination_location_id": transfer.destination_location_id,
        "destination_location_name": (
            transfer.destination_location.name
            if transfer.destination_location
            else None
        ),
        "destination_parent_name": (
            transfer.destination_location.parent.name
            if transfer.destination_location and transfer.destination_location.parent
            else None
        ),
        "quantity": transfer.quantity,
        "source_quantity_before": transfer.source_quantity_before,
        "source_quantity_after": transfer.source_quantity_after,
        "destination_quantity_before": transfer.destination_quantity_before,
        "destination_quantity_after": transfer.destination_quantity_after,
        "note": transfer.note,
        "created_by": transfer.created_by,
        "created_at": transfer.created_at,
    }


@router.get(
    "/products/{product_id}/transfers",
    response_model=list[s.StockTransferOut],
    tags=["Existencias"],
)
def list_stock_transfers(product_id: int, db: Session = Depends(get_db)):
    if db.get(m.Product, product_id) is None:
        raise HTTPException(status_code=404, detail="Producto no encontrado")

    transfers = db.scalars(
        select(m.StockTransfer)
        .options(
            selectinload(m.StockTransfer.source_location).selectinload(m.Location.parent),
            selectinload(m.StockTransfer.destination_location).selectinload(m.Location.parent),
        )
        .where(m.StockTransfer.product_id == product_id)
        .order_by(m.StockTransfer.created_at.desc())
    ).all()

    return [
        {
            "id": transfer.id,
            "product_id": transfer.product_id,
            "source_location_id": transfer.source_location_id,
            "source_location_name": (
                transfer.source_location.name if transfer.source_location else None
            ),
            "source_parent_name": (
                transfer.source_location.parent.name
                if transfer.source_location and transfer.source_location.parent
                else None
            ),
            "destination_location_id": transfer.destination_location_id,
            "destination_location_name": (
                transfer.destination_location.name
                if transfer.destination_location
                else None
            ),
            "destination_parent_name": (
                transfer.destination_location.parent.name
                if transfer.destination_location and transfer.destination_location.parent
                else None
            ),
            "quantity": transfer.quantity,
            "source_quantity_before": transfer.source_quantity_before,
            "source_quantity_after": transfer.source_quantity_after,
            "destination_quantity_before": transfer.destination_quantity_before,
            "destination_quantity_after": transfer.destination_quantity_after,
            "note": transfer.note,
            "created_by": transfer.created_by,
            "created_at": transfer.created_at,
        }
        for transfer in transfers
    ]
