from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.resolve_result import ResolveResult





T = TypeVar("T", bound="ResolveResponse")



@_attrs_define
class ResolveResponse:
    """ 
        Attributes:
            matched (int):
            ambiguous (int):
            not_found (int):
            invalid (int):
            results (list['ResolveResult']):
     """

    matched: int
    ambiguous: int
    not_found: int
    invalid: int
    results: list['ResolveResult']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.resolve_result import ResolveResult
        matched = self.matched

        ambiguous = self.ambiguous

        not_found = self.not_found

        invalid = self.invalid

        results = []
        for results_item_data in self.results:
            results_item = results_item_data.to_dict()
            results.append(results_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "matched": matched,
            "ambiguous": ambiguous,
            "not_found": not_found,
            "invalid": invalid,
            "results": results,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.resolve_result import ResolveResult
        d = dict(src_dict)
        matched = d.pop("matched")

        ambiguous = d.pop("ambiguous")

        not_found = d.pop("not_found")

        invalid = d.pop("invalid")

        results = []
        _results = d.pop("results")
        for results_item_data in (_results):
            results_item = ResolveResult.from_dict(results_item_data)



            results.append(results_item)


        resolve_response = cls(
            matched=matched,
            ambiguous=ambiguous,
            not_found=not_found,
            invalid=invalid,
            results=results,
        )


        resolve_response.additional_properties = d
        return resolve_response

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
