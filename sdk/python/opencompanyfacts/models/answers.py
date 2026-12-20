from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast






T = TypeVar("T", bound="Answers")



@_attrs_define
class Answers:
    """ 
        Attributes:
            tolerance (list[int]): five answers, each 1, 3 or 5
            willingness (list[int]): five answers, each 1, 3 or 5
     """

    tolerance: list[int]
    willingness: list[int]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        tolerance = self.tolerance



        willingness = self.willingness




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "tolerance": tolerance,
            "willingness": willingness,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        tolerance = cast(list[int], d.pop("tolerance"))


        willingness = cast(list[int], d.pop("willingness"))


        answers = cls(
            tolerance=tolerance,
            willingness=willingness,
        )


        answers.additional_properties = d
        return answers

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
