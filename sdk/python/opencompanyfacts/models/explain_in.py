from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.explain_in_language import ExplainInLanguage
from ..types import UNSET, Unset
from typing import Union






T = TypeVar("T", bound="ExplainIn")



@_attrs_define
class ExplainIn:
    """ 
        Attributes:
            company (str):
            line_item (str):
            fiscal_year (int):
            language (Union[Unset, ExplainInLanguage]):  Default: ExplainInLanguage.EN.
     """

    company: str
    line_item: str
    fiscal_year: int
    language: Union[Unset, ExplainInLanguage] = ExplainInLanguage.EN
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        company = self.company

        line_item = self.line_item

        fiscal_year = self.fiscal_year

        language: Union[Unset, str] = UNSET
        if not isinstance(self.language, Unset):
            language = self.language.value



        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company": company,
            "line_item": line_item,
            "fiscal_year": fiscal_year,
        })
        if language is not UNSET:
            field_dict["language"] = language

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        company = d.pop("company")

        line_item = d.pop("line_item")

        fiscal_year = d.pop("fiscal_year")

        _language = d.pop("language", UNSET)
        language: Union[Unset, ExplainInLanguage]
        if isinstance(_language,  Unset):
            language = UNSET
        else:
            language = ExplainInLanguage(_language)




        explain_in = cls(
            company=company,
            line_item=line_item,
            fiscal_year=fiscal_year,
            language=language,
        )


        explain_in.additional_properties = d
        return explain_in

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
