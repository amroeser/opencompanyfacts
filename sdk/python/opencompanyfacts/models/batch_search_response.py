from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.batch_filing_result import BatchFilingResult





T = TypeVar("T", bound="BatchSearchResponse")



@_attrs_define
class BatchSearchResponse:
    """ 
        Attributes:
            q (str):
            mode (str):
            filings (list['BatchFilingResult']):
     """

    q: str
    mode: str
    filings: list['BatchFilingResult']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.batch_filing_result import BatchFilingResult
        q = self.q

        mode = self.mode

        filings = []
        for filings_item_data in self.filings:
            filings_item = filings_item_data.to_dict()
            filings.append(filings_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "q": q,
            "mode": mode,
            "filings": filings,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.batch_filing_result import BatchFilingResult
        d = dict(src_dict)
        q = d.pop("q")

        mode = d.pop("mode")

        filings = []
        _filings = d.pop("filings")
        for filings_item_data in (_filings):
            filings_item = BatchFilingResult.from_dict(filings_item_data)



            filings.append(filings_item)


        batch_search_response = cls(
            q=q,
            mode=mode,
            filings=filings,
        )


        batch_search_response.additional_properties = d
        return batch_search_response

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
