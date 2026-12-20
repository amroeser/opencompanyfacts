from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.draft_in_language import DraftInLanguage
from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="DraftIn")



@_attrs_define
class DraftIn:
    """ 
        Attributes:
            company (str):
            section (str):
            notes (Union[None, Unset, str]): The student's own notes or current draft
            language (Union[Unset, DraftInLanguage]):  Default: DraftInLanguage.EN.
     """

    company: str
    section: str
    notes: Union[None, Unset, str] = UNSET
    language: Union[Unset, DraftInLanguage] = DraftInLanguage.EN
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        company = self.company

        section = self.section

        notes: Union[None, Unset, str]
        if isinstance(self.notes, Unset):
            notes = UNSET
        else:
            notes = self.notes

        language: Union[Unset, str] = UNSET
        if not isinstance(self.language, Unset):
            language = self.language.value



        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company": company,
            "section": section,
        })
        if notes is not UNSET:
            field_dict["notes"] = notes
        if language is not UNSET:
            field_dict["language"] = language

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        company = d.pop("company")

        section = d.pop("section")

        def _parse_notes(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        notes = _parse_notes(d.pop("notes", UNSET))


        _language = d.pop("language", UNSET)
        language: Union[Unset, DraftInLanguage]
        if isinstance(_language,  Unset):
            language = UNSET
        else:
            language = DraftInLanguage(_language)




        draft_in = cls(
            company=company,
            section=section,
            notes=notes,
            language=language,
        )


        draft_in.additional_properties = d
        return draft_in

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
