from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.job_in_language import JobInLanguage
from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="JobIn")



@_attrs_define
class JobIn:
    """ 
        Attributes:
            company (str):
            language (Union[Unset, JobInLanguage]):  Default: JobInLanguage.EN.
            budget_tokens (Union[None, Unset, int]):
     """

    company: str
    language: Union[Unset, JobInLanguage] = JobInLanguage.EN
    budget_tokens: Union[None, Unset, int] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        company = self.company

        language: Union[Unset, str] = UNSET
        if not isinstance(self.language, Unset):
            language = self.language.value


        budget_tokens: Union[None, Unset, int]
        if isinstance(self.budget_tokens, Unset):
            budget_tokens = UNSET
        else:
            budget_tokens = self.budget_tokens


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company": company,
        })
        if language is not UNSET:
            field_dict["language"] = language
        if budget_tokens is not UNSET:
            field_dict["budget_tokens"] = budget_tokens

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        company = d.pop("company")

        _language = d.pop("language", UNSET)
        language: Union[Unset, JobInLanguage]
        if isinstance(_language,  Unset):
            language = UNSET
        else:
            language = JobInLanguage(_language)




        def _parse_budget_tokens(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        budget_tokens = _parse_budget_tokens(d.pop("budget_tokens", UNSET))


        job_in = cls(
            company=company,
            language=language,
            budget_tokens=budget_tokens,
        )


        job_in.additional_properties = d
        return job_in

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
