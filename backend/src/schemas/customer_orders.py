from datetime import date

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OrderItemCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    product_name: str = Field(min_length=1, max_length=200)
    customer_code: str = Field(default='', max_length=200)
    factory_code: str = Field(default='', max_length=200)
    appearance: str = Field(default='', max_length=200)
    order_quantity: int = Field(strict=True, gt=0, le=2147483647)


class CustomerOrderCreate(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    customer_id: int = Field(gt=0)
    order_no: str = Field(min_length=1, max_length=200)
    order_date: date
    delivery_date: date
    note: str = Field(default='', max_length=1000)
    items: list[OrderItemCreate] = Field(min_length=1)

    @model_validator(mode='after')
    def valid_order(self):
        if self.delivery_date < self.order_date:
            raise ValueError('交货日期不能早于下单日期')
        return self


class CustomerOrderClose(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(strict=True, gt=0)
