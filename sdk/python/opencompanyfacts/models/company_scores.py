from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union

if TYPE_CHECKING:
  from ..models.company_scores_filings import CompanyScoresFilings
  from ..models.score_out import ScoreOut
  from ..models.company_scores_sources import CompanyScoresSources
  from ..models.company_scores_history import CompanyScoresHistory





T = TypeVar("T", bound="CompanyScores")



@_attrs_define
class CompanyScores:
    """ 
        Attributes:
            fiscal_year (Union[None, int]):
            scores (list['ScoreOut']):
            history (CompanyScoresHistory):
            sources (Union[Unset, CompanyScoresSources]):
            filings (Union[Unset, CompanyScoresFilings]):
     """

    fiscal_year: Union[None, int]
    scores: list['ScoreOut']
    history: 'CompanyScoresHistory'
    sources: Union[Unset, 'CompanyScoresSources'] = UNSET
    filings: Union[Unset, 'CompanyScoresFilings'] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.company_scores_filings import CompanyScoresFilings
        from ..models.score_out import ScoreOut
        from ..models.company_scores_sources import CompanyScoresSources
        from ..models.company_scores_history import CompanyScoresHistory
        fiscal_year: Union[None, int]
        fiscal_year = self.fiscal_year

        scores = []
        for scores_item_data in self.scores:
            scores_item = scores_item_data.to_dict()
            scores.append(scores_item)



        history = self.history.to_dict()

        sources: Union[Unset, dict[str, Any]] = UNSET
        if not isinstance(self.sources, Unset):
            sources = self.sources.to_dict()

        filings: Union[Unset, dict[str, Any]] = UNSET
        if not isinstance(self.filings, Unset):
            filings = self.filings.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "fiscal_year": fiscal_year,
            "scores": scores,
            "history": history,
        })
        if sources is not UNSET:
            field_dict["sources"] = sources
        if filings is not UNSET:
            field_dict["filings"] = filings

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.company_scores_filings import CompanyScoresFilings
        from ..models.score_out import ScoreOut
        from ..models.company_scores_sources import CompanyScoresSources
        from ..models.company_scores_history import CompanyScoresHistory
        d = dict(src_dict)
        def _parse_fiscal_year(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        fiscal_year = _parse_fiscal_year(d.pop("fiscal_year"))


        scores = []
        _scores = d.pop("scores")
        for scores_item_data in (_scores):
            scores_item = ScoreOut.from_dict(scores_item_data)



            scores.append(scores_item)


        history = CompanyScoresHistory.from_dict(d.pop("history"))




        _sources = d.pop("sources", UNSET)
        sources: Union[Unset, CompanyScoresSources]
        if isinstance(_sources,  Unset):
            sources = UNSET
        else:
            sources = CompanyScoresSources.from_dict(_sources)




        _filings = d.pop("filings", UNSET)
        filings: Union[Unset, CompanyScoresFilings]
        if isinstance(_filings,  Unset):
            filings = UNSET
        else:
            filings = CompanyScoresFilings.from_dict(_filings)




        company_scores = cls(
            fiscal_year=fiscal_year,
            scores=scores,
            history=history,
            sources=sources,
            filings=filings,
        )


        company_scores.additional_properties = d
        return company_scores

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
