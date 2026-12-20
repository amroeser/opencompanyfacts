from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.review_in_language import ReviewInLanguage
from ..types import UNSET, Unset
from typing import cast
from typing import Union

if TYPE_CHECKING:
  from ..models.review_in_report import ReviewInReport





T = TypeVar("T", bound="ReviewIn")



@_attrs_define
class ReviewIn:
    """ 
        Attributes:
            report (ReviewInReport):
            language (Union[Unset, ReviewInLanguage]):  Default: ReviewInLanguage.EN.
     """

    report: 'ReviewInReport'
    language: Union[Unset, ReviewInLanguage] = ReviewInLanguage.EN
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.review_in_report import ReviewInReport
        report = self.report.to_dict()

        language: Union[Unset, str] = UNSET
        if not isinstance(self.language, Unset):
            language = self.language.value



        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "report": report,
        })
        if language is not UNSET:
            field_dict["language"] = language

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.review_in_report import ReviewInReport
        d = dict(src_dict)
        report = ReviewInReport.from_dict(d.pop("report"))




        _language = d.pop("language", UNSET)
        language: Union[Unset, ReviewInLanguage]
        if isinstance(_language,  Unset):
            language = UNSET
        else:
            language = ReviewInLanguage(_language)




        review_in = cls(
            report=report,
            language=language,
        )


        review_in.additional_properties = d
        return review_in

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
