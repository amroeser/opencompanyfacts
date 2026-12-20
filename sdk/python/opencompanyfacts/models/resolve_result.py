from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.resolve_result_status import ResolveResultStatus
from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union

if TYPE_CHECKING:
  from ..models.company_ref import CompanyRef





T = TypeVar("T", bound="ResolveResult")



@_attrs_define
class ResolveResult:
    """ 
        Attributes:
            index (int):
            input_ (str):
            id_type (str):
            status (ResolveResultStatus):
            method (Union[None, Unset, str]):
            score (Union[None, Unset, float]):
            company (Union['CompanyRef', None, Unset]):
            candidates (Union[Unset, list['CompanyRef']]):
     """

    index: int
    input_: str
    id_type: str
    status: ResolveResultStatus
    method: Union[None, Unset, str] = UNSET
    score: Union[None, Unset, float] = UNSET
    company: Union['CompanyRef', None, Unset] = UNSET
    candidates: Union[Unset, list['CompanyRef']] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.company_ref import CompanyRef
        index = self.index

        input_ = self.input_

        id_type = self.id_type

        status = self.status.value

        method: Union[None, Unset, str]
        if isinstance(self.method, Unset):
            method = UNSET
        else:
            method = self.method

        score: Union[None, Unset, float]
        if isinstance(self.score, Unset):
            score = UNSET
        else:
            score = self.score

        company: Union[None, Unset, dict[str, Any]]
        if isinstance(self.company, Unset):
            company = UNSET
        elif isinstance(self.company, CompanyRef):
            company = self.company.to_dict()
        else:
            company = self.company

        candidates: Union[Unset, list[dict[str, Any]]] = UNSET
        if not isinstance(self.candidates, Unset):
            candidates = []
            for candidates_item_data in self.candidates:
                candidates_item = candidates_item_data.to_dict()
                candidates.append(candidates_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "index": index,
            "input": input_,
            "id_type": id_type,
            "status": status,
        })
        if method is not UNSET:
            field_dict["method"] = method
        if score is not UNSET:
            field_dict["score"] = score
        if company is not UNSET:
            field_dict["company"] = company
        if candidates is not UNSET:
            field_dict["candidates"] = candidates

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.company_ref import CompanyRef
        d = dict(src_dict)
        index = d.pop("index")

        input_ = d.pop("input")

        id_type = d.pop("id_type")

        status = ResolveResultStatus(d.pop("status"))




        def _parse_method(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        method = _parse_method(d.pop("method", UNSET))


        def _parse_score(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        score = _parse_score(d.pop("score", UNSET))


        def _parse_company(data: object) -> Union['CompanyRef', None, Unset]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                company_type_0 = CompanyRef.from_dict(data)



                return company_type_0
            except: # noqa: E722
                pass
            return cast(Union['CompanyRef', None, Unset], data)

        company = _parse_company(d.pop("company", UNSET))


        candidates = []
        _candidates = d.pop("candidates", UNSET)
        for candidates_item_data in (_candidates or []):
            candidates_item = CompanyRef.from_dict(candidates_item_data)



            candidates.append(candidates_item)


        resolve_result = cls(
            index=index,
            input_=input_,
            id_type=id_type,
            status=status,
            method=method,
            score=score,
            company=company,
            candidates=candidates,
        )


        resolve_result.additional_properties = d
        return resolve_result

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
