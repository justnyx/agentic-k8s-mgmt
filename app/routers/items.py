import asyncio
import random
import time
from typing import List

from fastapi import APIRouter, HTTPException

from app.metrics import (
    item_processing_duration,
    items_created_total,
    items_deleted_total,
)
from app.models import CreateItemRequest, Item, UpdateItemRequest

router = APIRouter(prefix="/items", tags=["items"])

_store: dict[int, Item] = {
    i: Item(
        id=i,
        name=f"Item {i}",
        description=f"Pre-seeded item number {i}",
        price=round(random.uniform(1.0, 99.9), 2),
        in_stock=random.choice([True, False]),
    )
    for i in range(1, 21)
}
_next_id: int = 21


@router.get("", response_model=List[Item], summary="List items")
async def list_items(limit: int = 20, offset: int = 0) -> List[Item]:
    """Return a paginated list of all items."""
    items = list(_store.values())
    return items[offset : offset + limit]


@router.get("/{item_id}", response_model=Item, summary="Get item by ID")
async def get_item(item_id: int) -> Item:
    """Return a single item by its ID."""
    item = _store.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    return item


@router.post("", response_model=Item, status_code=201, summary="Create item")
async def create_item(payload: CreateItemRequest) -> Item:
    """Create a new item. Simulates a short processing delay."""
    global _next_id

    start = time.perf_counter()
    await asyncio.sleep(random.uniform(0.005, 0.03))
    elapsed = time.perf_counter() - start

    item = Item(id=_next_id, **payload.model_dump())
    _store[_next_id] = item
    _next_id += 1

    items_created_total.inc()
    item_processing_duration.observe(elapsed)
    return item


@router.put("/{item_id}", response_model=Item, summary="Update item")
async def update_item(item_id: int, payload: UpdateItemRequest) -> Item:
    """Partially update an existing item."""
    item = _store.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")

    start = time.perf_counter()
    await asyncio.sleep(random.uniform(0.003, 0.015))
    elapsed = time.perf_counter() - start

    updated = item.model_copy(update={k: v for k, v in payload.model_dump().items() if v is not None})
    _store[item_id] = updated

    item_processing_duration.observe(elapsed)
    return updated


@router.delete("/{item_id}", status_code=204, summary="Delete item")
async def delete_item(item_id: int) -> None:
    """Delete an item by ID."""
    if item_id not in _store:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    del _store[item_id]
    items_deleted_total.inc()
