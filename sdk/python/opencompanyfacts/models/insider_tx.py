from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="InsiderTx")



@_attrs_define
class InsiderTx:
    """ 
        Attributes:
            person_name (str):
            relationship (Union[None, str]):
            form (str):
            filed_on (Union[None, str]):
            transaction_date (Union[None, str]):
            transaction_code (Union[None, str]):
            code_label (Union[None, str]):
            security_title (Union[None, str]):
            shares (Union[None, float]):
            price (Union[None, float]):
            value (Union[None, float]):
            acquired_disposed (Union[None, str]):
            shares_after (Union[None, float]):
            is_derivative (bool):
            accession (str):
            filing_url (str):
     """

    person_name: str
    relationship: Union[None, str]
    form: str
    filed_on: Union[None, str]
    transaction_date: Union[None, str]
    transaction_code: Union[None, str]
    code_label: Union[None, str]
    security_title: Union[None, str]
    shares: Union[None, float]
    price: Union[None, float]
    value: Union[None, float]
    acquired_disposed: Union[None, str]
    shares_after: Union[None, float]
    is_derivative: bool
    accession: str
    filing_url: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        person_name = self.person_name

        relationship: Union[None, str]
        relationship = self.relationship

        form = self.form

        filed_on: Union[None, str]
        filed_on = self.filed_on

        transaction_date: Union[None, str]
        transaction_date = self.transaction_date

        transaction_code: Union[None, str]
        transaction_code = self.transaction_code

        code_label: Union[None, str]
        code_label = self.code_label

        security_title: Union[None, str]
        security_title = self.security_title

        shares: Union[None, float]
        shares = self.shares

        price: Union[None, float]
        price = self.price

        value: Union[None, float]
        value = self.value

        acquired_disposed: Union[None, str]
        acquired_disposed = self.acquired_disposed

        shares_after: Union[None, float]
        shares_after = self.shares_after

        is_derivative = self.is_derivative

        accession = self.accession

        filing_url = self.filing_url


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "person_name": person_name,
            "relationship": relationship,
            "form": form,
            "filed_on": filed_on,
            "transaction_date": transaction_date,
            "transaction_code": transaction_code,
            "code_label": code_label,
            "security_title": security_title,
            "shares": shares,
            "price": price,
            "value": value,
            "acquired_disposed": acquired_disposed,
            "shares_after": shares_after,
            "is_derivative": is_derivative,
            "accession": accession,
            "filing_url": filing_url,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        person_name = d.pop("person_name")

        def _parse_relationship(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        relationship = _parse_relationship(d.pop("relationship"))


        form = d.pop("form")

        def _parse_filed_on(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        filed_on = _parse_filed_on(d.pop("filed_on"))


        def _parse_transaction_date(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        transaction_date = _parse_transaction_date(d.pop("transaction_date"))


        def _parse_transaction_code(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        transaction_code = _parse_transaction_code(d.pop("transaction_code"))


        def _parse_code_label(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        code_label = _parse_code_label(d.pop("code_label"))


        def _parse_security_title(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        security_title = _parse_security_title(d.pop("security_title"))


        def _parse_shares(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        shares = _parse_shares(d.pop("shares"))


        def _parse_price(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        price = _parse_price(d.pop("price"))


        def _parse_value(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        value = _parse_value(d.pop("value"))


        def _parse_acquired_disposed(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        acquired_disposed = _parse_acquired_disposed(d.pop("acquired_disposed"))


        def _parse_shares_after(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        shares_after = _parse_shares_after(d.pop("shares_after"))


        is_derivative = d.pop("is_derivative")

        accession = d.pop("accession")

        filing_url = d.pop("filing_url")

        insider_tx = cls(
            person_name=person_name,
            relationship=relationship,
            form=form,
            filed_on=filed_on,
            transaction_date=transaction_date,
            transaction_code=transaction_code,
            code_label=code_label,
            security_title=security_title,
            shares=shares,
            price=price,
            value=value,
            acquired_disposed=acquired_disposed,
            shares_after=shares_after,
            is_derivative=is_derivative,
            accession=accession,
            filing_url=filing_url,
        )


        insider_tx.additional_properties = d
        return insider_tx

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
