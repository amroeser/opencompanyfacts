from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.batch_passage import BatchPassage





T = TypeVar("T", bound="BatchFilingResult")



@_attrs_define
class BatchFilingResult:
    """ 
        Attributes:
            filing_id (str):
            filing_title (Union[None, str]):
            company_name (Union[None, str]):
            company_slug (Union[None, str]):
            found (bool):
            has_text (bool):
            passages (list['BatchPassage']):
     """

    filing_id: str
    filing_title: Union[None, str]
    company_name: Union[None, str]
    company_slug: Union[None, str]
    found: bool
    has_text: bool
    passages: list['BatchPassage']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.batch_passage import BatchPassage
        filing_id = self.filing_id

        filing_title: Union[None, str]
        filing_title = self.filing_title

        company_name: Union[None, str]
        company_name = self.company_name

        company_slug: Union[None, str]
        company_slug = self.company_slug

        found = self.found

        has_text = self.has_text

        passages = []
        for passages_item_data in self.passages:
            passages_item = passages_item_data.to_dict()
            passages.append(passages_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "filing_id": filing_id,
            "filing_title": filing_title,
            "company_name": company_name,
            "company_slug": company_slug,
            "found": found,
            "has_text": has_text,
            "passages": passages,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.batch_passage import BatchPassage
        d = dict(src_dict)
        filing_id = d.pop("filing_id")

        def _parse_filing_title(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        filing_title = _parse_filing_title(d.pop("filing_title"))


        def _parse_company_name(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        company_name = _parse_company_name(d.pop("company_name"))


        def _parse_company_slug(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        company_slug = _parse_company_slug(d.pop("company_slug"))


        found = d.pop("found")

        has_text = d.pop("has_text")

        passages = []
        _passages = d.pop("passages")
        for passages_item_data in (_passages):
            passages_item = BatchPassage.from_dict(passages_item_data)



            passages.append(passages_item)


        batch_filing_result = cls(
            filing_id=filing_id,
            filing_title=filing_title,
            company_name=company_name,
            company_slug=company_slug,
            found=found,
            has_text=has_text,
            passages=passages,
        )


        batch_filing_result.additional_properties = d
        return batch_filing_result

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
