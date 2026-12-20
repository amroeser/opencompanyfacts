from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.batch_search_request_mode import BatchSearchRequestMode
from ..types import UNSET, Unset
from typing import cast
from typing import Union






T = TypeVar("T", bound="BatchSearchRequest")



@_attrs_define
class BatchSearchRequest:
    """ 
        Attributes:
            q (str):
            filing_ids (list[str]):
            mode (Union[Unset, BatchSearchRequestMode]):  Default: BatchSearchRequestMode.HYBRID.
            k_per_filing (Union[Unset, int]):  Default: 3.
     """

    q: str
    filing_ids: list[str]
    mode: Union[Unset, BatchSearchRequestMode] = BatchSearchRequestMode.HYBRID
    k_per_filing: Union[Unset, int] = 3
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        q = self.q

        filing_ids = self.filing_ids



        mode: Union[Unset, str] = UNSET
        if not isinstance(self.mode, Unset):
            mode = self.mode.value


        k_per_filing = self.k_per_filing


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "q": q,
            "filing_ids": filing_ids,
        })
        if mode is not UNSET:
            field_dict["mode"] = mode
        if k_per_filing is not UNSET:
            field_dict["k_per_filing"] = k_per_filing

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        q = d.pop("q")

        filing_ids = cast(list[str], d.pop("filing_ids"))


        _mode = d.pop("mode", UNSET)
        mode: Union[Unset, BatchSearchRequestMode]
        if isinstance(_mode,  Unset):
            mode = UNSET
        else:
            mode = BatchSearchRequestMode(_mode)




        k_per_filing = d.pop("k_per_filing", UNSET)

        batch_search_request = cls(
            q=q,
            filing_ids=filing_ids,
            mode=mode,
            k_per_filing=k_per_filing,
        )


        batch_search_request.additional_properties = d
        return batch_search_request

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
