from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.score_out_details import ScoreOutDetails





T = TypeVar("T", bound="ScoreOut")



@_attrs_define
class ScoreOut:
    """ 
        Attributes:
            score (str):
            value (Union[None, float]):
            zone (Union[None, str]):
            model (Union[None, str]):
            n_inputs (Union[None, int]):
            applicable (bool):
            details (ScoreOutDetails):
     """

    score: str
    value: Union[None, float]
    zone: Union[None, str]
    model: Union[None, str]
    n_inputs: Union[None, int]
    applicable: bool
    details: 'ScoreOutDetails'
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.score_out_details import ScoreOutDetails
        score = self.score

        value: Union[None, float]
        value = self.value

        zone: Union[None, str]
        zone = self.zone

        model: Union[None, str]
        model = self.model

        n_inputs: Union[None, int]
        n_inputs = self.n_inputs

        applicable = self.applicable

        details = self.details.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "score": score,
            "value": value,
            "zone": zone,
            "model": model,
            "n_inputs": n_inputs,
            "applicable": applicable,
            "details": details,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.score_out_details import ScoreOutDetails
        d = dict(src_dict)
        score = d.pop("score")

        def _parse_value(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        value = _parse_value(d.pop("value"))


        def _parse_zone(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        zone = _parse_zone(d.pop("zone"))


        def _parse_model(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        model = _parse_model(d.pop("model"))


        def _parse_n_inputs(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        n_inputs = _parse_n_inputs(d.pop("n_inputs"))


        applicable = d.pop("applicable")

        details = ScoreOutDetails.from_dict(d.pop("details"))




        score_out = cls(
            score=score,
            value=value,
            zone=zone,
            model=model,
            n_inputs=n_inputs,
            applicable=applicable,
            details=details,
        )


        score_out.additional_properties = d
        return score_out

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
