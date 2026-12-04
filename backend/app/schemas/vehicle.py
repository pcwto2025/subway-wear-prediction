"""
车辆相关的Pydantic模型
"""
from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Annotated, Literal, Optional
from datetime import date
from uuid import UUID


class VehicleBase(BaseModel):
    vehicle_code: str
    model: str
    line_number: str
    manufacture_date: date
    commissioning_date: date
    total_mileage: float
    status: str = "active"


VehicleStatus = Literal["active", "maintenance", "retired"]
VehicleCode = Annotated[str, Field(min_length=1, max_length=50)]
LineNumber = Annotated[str, Field(min_length=1, max_length=20)]
ModelName = Annotated[str, Field(min_length=1, max_length=100)]


class VehicleWrite(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def normalize_aliases(cls, data):
        if not isinstance(data, dict):
            return data
        fields = data.copy()
        for legacy, current in (("vehicle_number", "vehicle_code"), ("line", "line_number"),
                                ("commission_date", "commissioning_date")):
            if legacy in fields:
                if current in fields and fields[legacy] != fields[current]:
                    raise ValueError(f"Conflicting fields: {legacy} and {current}")
                fields[current] = fields.pop(legacy)
        return fields


class VehicleCreate(VehicleBase, VehicleWrite):
    vehicle_code: VehicleCode
    line_number: LineNumber
    model: ModelName
    status: VehicleStatus = "active"


class VehicleUpdate(VehicleWrite):
    vehicle_code: Optional[VehicleCode] = None
    model: Optional[ModelName] = None
    line_number: Optional[LineNumber] = None
    manufacture_date: Optional[date] = None
    commissioning_date: Optional[date] = None
    total_mileage: Optional[float] = None
    status: Optional[VehicleStatus] = None

    @field_validator("*")
    @classmethod
    def supplied_fields_must_have_values(cls, value):
        if value is None:
            raise ValueError("Supply a value or omit this field")
        return value


class Vehicle(VehicleBase):
    # Legacy rows may omit these values. Creation still requires complete fields.
    model: Optional[str]
    manufacture_date: Optional[date]
    commissioning_date: Optional[date]
    total_mileage: Optional[float]
    status: Optional[str]
    id: UUID
    
    class Config:
        from_attributes = True