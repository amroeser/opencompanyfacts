from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import Union

if TYPE_CHECKING:
  from ..models.version_in_report import VersionInReport





T = TypeVar("T", bound="VersionIn")



@_attrs_define
class VersionIn:
    """ 
        Attributes:
            report (VersionInReport):
            confirm_recommendation (Union[Unset, bool]):  Default: False.
     """

    report: 'VersionInReport'
    confirm_recommendation: Union[Unset, bool] = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.version_in_report import VersionInReport
        report = self.report.to_dict()

        confirm_recommendation = self.confirm_recommendation


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "report": report,
        })
        if confirm_recommendation is not UNSET:
            field_dict["confirm_recommendation"] = confirm_recommendation

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.version_in_report import VersionInReport
        d = dict(src_dict)
        report = VersionInReport.from_dict(d.pop("report"))




        confirm_recommendation = d.pop("confirm_recommendation", UNSET)

        version_in = cls(
            report=report,
            confirm_recommendation=confirm_recommendation,
        )


        version_in.additional_properties = d
        return version_in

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
