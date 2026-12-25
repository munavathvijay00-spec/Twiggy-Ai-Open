from pydantic import BaseModel


class Dish(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class Restaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    matches: list[Dish]


class Line(Dish):
    quantity: int


class Cart(BaseModel):
    items: list[Line]
    total: int
    budget: int
    eta_minutes: int


class Preview(Cart):
    confirmation_id: str
    expires_in_seconds: int
    requires_extra_confirmation: bool
    over_budget: bool


class Status(BaseModel):
    order_id: str
    status: str


class Receipt(Status):
    total: int
    simulation: bool


class Tracking(Status):
    order: Cart
