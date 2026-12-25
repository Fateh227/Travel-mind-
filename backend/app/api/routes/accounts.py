from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.database import shared_trips

router = APIRouter(prefix="/api", tags=["accounts and shared trips"])
bearer = HTTPBearer(auto_error=False)


class AccountCredentials(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=24)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class SharedTripInput(BaseModel):
    plan: dict


class SharedTripUpdateInput(BaseModel):
    plan: dict
    expectedUpdatedAt: str = Field(min_length=1, max_length=40)


class ShareMemberInput(BaseModel):
    username: str = Field(min_length=3, max_length=24)
    role: str = Field(default="editor", pattern="^(viewer|editor)$")


def current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> dict:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Sign in to access shared trips.")
    user = shared_trips.user_for_session(credentials.credentials)
    if user is None:
        raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.")
    return user


@router.post("/accounts/register")
def register_account(credentials: AccountCredentials):
    if not credentials.username or not credentials.email:
        raise HTTPException(status_code=422, detail="Email and username are required to create an account.")
    try:
        user = shared_trips.create_user(credentials.username, credentials.email, credentials.password)
    except ValueError as exc:
        raise HTTPException(status_code=409 if "already in use" in str(exc) else 422, detail=str(exc)) from exc
    return {"token": shared_trips.create_session(user["id"]), "user": user}


@router.post("/accounts/login")
def login_account(credentials: AccountCredentials):
    identifier = credentials.email or credentials.username
    if not identifier:
        raise HTTPException(status_code=422, detail="Enter your email address.")
    user = shared_trips.authenticate_user(identifier, credentials.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return {"token": shared_trips.create_session(user["id"]), "user": user}


@router.get("/accounts/me")
def get_current_account(user: Annotated[dict, Depends(current_user)]):
    return user


@router.delete("/accounts/session")
def logout_account(
    user: Annotated[dict, Depends(current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    if credentials:
        shared_trips.revoke_session(credentials.credentials)
    return {"status": "signed_out"}


@router.post("/shared-trips")
def save_shared_trip(body: SharedTripInput, user: Annotated[dict, Depends(current_user)]):
    try:
        return shared_trips.create_shared_trip(user, body.plan)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/shared-trips")
def list_shared_trips(user: Annotated[dict, Depends(current_user)]):
    return {"items": shared_trips.list_shared_trips(user)}


@router.get("/shared-trips/{trip_id}")
def load_shared_trip(trip_id: str, user: Annotated[dict, Depends(current_user)]):
    trip = shared_trips.get_shared_trip(user, trip_id)
    if trip is None:
        raise HTTPException(status_code=404, detail="Trip not found or access has not been accepted.")
    return trip


@router.put("/shared-trips/{trip_id}")
def update_shared_trip(trip_id: str, body: SharedTripUpdateInput, user: Annotated[dict, Depends(current_user)]):
    accessible = shared_trips.get_shared_trip(user, trip_id)
    if accessible is None:
        raise HTTPException(status_code=404, detail="Trip not found or access has not been accepted.")
    if accessible["role"] == "viewer":
        raise HTTPException(status_code=403, detail="Viewer access cannot edit this trip.")
    try:
        updated = shared_trips.update_shared_trip(user, trip_id, body.plan, body.expectedUpdatedAt)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if updated and updated.get("error") == "conflict":
        raise HTTPException(status_code=409, detail="Another collaborator updated this trip. Reload it before syncing your changes.")
    return updated


@router.post("/shared-trips/{trip_id}/members")
def invite_member(trip_id: str, body: ShareMemberInput, user: Annotated[dict, Depends(current_user)]):
    try:
        result = shared_trips.invite_trip_member(user, trip_id, body.username, body.role)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if result.get("error") == "not_found":
        raise HTTPException(status_code=404, detail="Owned trip not found.")
    if result.get("error") == "user_not_found":
        raise HTTPException(status_code=404, detail="Create an account for this username before inviting them.")
    return result


@router.get("/shared-trips/{trip_id}/members")
def list_trip_members(trip_id: str, user: Annotated[dict, Depends(current_user)]):
    members = shared_trips.list_trip_members(user, trip_id)
    if members is None:
        raise HTTPException(status_code=404, detail="Owned trip not found.")
    return {"items": members}


@router.post("/shared-trips/{trip_id}/accept")
def accept_invitation(trip_id: str, user: Annotated[dict, Depends(current_user)]):
    if not shared_trips.accept_trip_invite(user, trip_id):
        raise HTTPException(status_code=404, detail="No pending invitation was found for this trip.")
    return shared_trips.get_shared_trip(user, trip_id)


@router.delete("/shared-trips/{trip_id}/members/{username}")
def revoke_invitation(trip_id: str, username: str, user: Annotated[dict, Depends(current_user)]):
    if not shared_trips.revoke_trip_member(user, trip_id, username):
        raise HTTPException(status_code=404, detail="Trip member not found.")
    return {"status": "access_revoked"}
